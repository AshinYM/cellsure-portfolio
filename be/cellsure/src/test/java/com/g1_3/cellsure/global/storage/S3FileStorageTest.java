package com.g1_3.cellsure.global.storage;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.nio.file.Path;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mockito.ArgumentCaptor;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import software.amazon.awssdk.core.ResponseInputStream;
import software.amazon.awssdk.core.sync.RequestBody;
import software.amazon.awssdk.http.AbortableInputStream;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.DeleteObjectRequest;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;
import software.amazon.awssdk.services.s3.model.GetObjectResponse;
import software.amazon.awssdk.services.s3.model.NoSuchKeyException;
import software.amazon.awssdk.services.s3.model.PutObjectRequest;
import software.amazon.awssdk.services.s3.model.S3Exception;

/** CELL-77: 운영 원본 보관. 실제 버킷·IRSA 권한은 EKS에서 합성 파일로 검증한다(infra/docs/cloud-connections.md). */
class S3FileStorageTest {

    @TempDir
    Path uploads;

    static final String BUCKET = "it-bucket";

    final S3Client s3 = mock(S3Client.class);
    final S3FileStorage storage = new S3FileStorage(s3, BUCKET);

    @Test
    void 같은_키가_없을_때만_쓰도록_조건을_붙여_버킷에_올린다() throws Exception {
        storage.store("ledgers/10/a.xlsx", write(uploads, new byte[] {1, 2, 3}));

        ArgumentCaptor<PutObjectRequest> request = ArgumentCaptor.forClass(PutObjectRequest.class);
        ArgumentCaptor<RequestBody> body = ArgumentCaptor.forClass(RequestBody.class);
        verify(s3).putObject(request.capture(), body.capture());
        assertThat(body.getValue().optionalContentLength()).hasValue(3L);
        for (int attempt = 0; attempt < 2; attempt++) {
            try (InputStream content = body.getValue().contentStreamProvider().newStream()) {
                assertThat(content.readAllBytes()).containsExactly(1, 2, 3);
            }
        }
        assertThat(request.getValue().bucket()).isEqualTo(BUCKET);
        assertThat(request.getValue().key()).isEqualTo("ledgers/10/a.xlsx");
        assertThat(request.getValue().ifNoneMatch()).isEqualTo("*");
        assertThat(request.getValue().contentType()).isEqualTo("application/octet-stream");
    }

    @Test
    void 같은_키가_이미_있으면_덮어쓰지_않고_실패한다() {
        given(s3.putObject(any(PutObjectRequest.class), any(RequestBody.class)))
                .willThrow(S3Exception.builder().statusCode(412).message("PreconditionFailed").build());

        assertThatThrownBy(() -> storage.store("a.xlsx", write(uploads, new byte[] {1})))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("a.xlsx");
    }

    @Test
    void 저장한_원본을_같은_키로_읽는다() throws Exception {
        given(s3.getObject(any(GetObjectRequest.class))).willReturn(new ResponseInputStream<>(
                GetObjectResponse.builder().build(), AbortableInputStream.create(new ByteArrayInputStream(new byte[] {7}))));

        try (InputStream in = storage.open("a.xlsx")) {
            assertThat(in.readAllBytes()).containsExactly(7);
        }
        ArgumentCaptor<GetObjectRequest> request = ArgumentCaptor.forClass(GetObjectRequest.class);
        verify(s3).getObject(request.capture());
        assertThat(request.getValue().bucket()).isEqualTo(BUCKET);
        assertThat(request.getValue().key()).isEqualTo("a.xlsx");
    }

    @Test
    void 없는_원본은_NOT_FOUND다() {
        given(s3.getObject(any(GetObjectRequest.class))).willThrow(NoSuchKeyException.builder().build());

        assertThatThrownBy(() -> storage.open("none.xlsx")).isInstanceOfSatisfying(BusinessException.class,
                e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.NOT_FOUND));
    }

    @Test
    void 실패한_업로드의_원본을_지운다() {
        storage.delete("a.xlsx");

        ArgumentCaptor<DeleteObjectRequest> request = ArgumentCaptor.forClass(DeleteObjectRequest.class);
        verify(s3).deleteObject(request.capture());
        assertThat(request.getValue().bucket()).isEqualTo(BUCKET);
        assertThat(request.getValue().key()).isEqualTo("a.xlsx");
    }

    @Test
    void 버킷이_있으면_S3를_없으면_로컬_디렉터리를_쓴다() {
        ApplicationContextRunner runner = new ApplicationContextRunner()
                .withUserConfiguration(LocalFileStorage.class, S3FileStorage.class)
                .withPropertyValues("cellsure.storage.local-dir=build/tmp/storage-test",
                        "cellsure.storage.s3-region=ap-northeast-2");

        runner.withPropertyValues("cellsure.storage.s3-bucket=" + BUCKET).run(context -> assertThat(context)
                .hasSingleBean(FileStorage.class).getBean(FileStorage.class).isInstanceOf(S3FileStorage.class));
        runner.withPropertyValues("cellsure.storage.s3-bucket=").run(context -> assertThat(context)
                .hasSingleBean(FileStorage.class).getBean(FileStorage.class).isInstanceOf(LocalFileStorage.class));
    }

    @Test
    void 버킷만_있고_리전이_없으면_기동을_멈춘다() {
        new ApplicationContextRunner().withUserConfiguration(S3FileStorage.class)
                .withPropertyValues("cellsure.storage.s3-bucket=" + BUCKET, "cellsure.storage.s3-region=")
                .run(context -> assertThat(context).hasFailed());
    }
}
