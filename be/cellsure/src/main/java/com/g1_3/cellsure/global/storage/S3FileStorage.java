package com.g1_3.cellsure.global.storage;

import java.io.InputStream;
import java.nio.file.Path;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnExpression;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

import software.amazon.awssdk.core.exception.SdkException;
import software.amazon.awssdk.core.sync.RequestBody;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.DeleteObjectRequest;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;
import software.amazon.awssdk.services.s3.model.NoSuchKeyException;
import software.amazon.awssdk.services.s3.model.PutObjectRequest;

/**
 * 운영 원본 보관(CELL-77, FR-M8-05). S3_BUCKET이 있을 때만 쓰고, 없으면 LocalFileStorage를 쓴다.
 * 자격 증명은 SDK 기본 체인(EKS IRSA 웹 자격 증명)에서 읽고 장기 Access Key를 두지 않는다.
 */
@Component
@ConditionalOnExpression("!'${cellsure.storage.s3-bucket:}'.isBlank()")
public class S3FileStorage implements FileStorage {

    /** 같은 키의 객체가 없을 때만 쓴다. 원본을 덮어쓰지 않는다(FR-M2-03). */
    static final String IF_ABSENT = "*";

    private final S3Client s3;
    private final String bucket;

    @Autowired
    public S3FileStorage(@Value("${cellsure.storage.s3-bucket}") String bucket,
            @Value("${cellsure.storage.s3-region:}") String region) {
        this(S3Client.builder().region(requireRegion(region)).build(), bucket);
    }

    S3FileStorage(S3Client s3, String bucket) {
        this.s3 = s3;
        this.bucket = bucket;
    }

    @Override
    public void store(String key, Path source) {
        try {
            s3.putObject(PutObjectRequest.builder().bucket(bucket).key(key).ifNoneMatch(IF_ABSENT)
                    .contentType(MediaType.APPLICATION_OCTET_STREAM_VALUE).build(),
                    RequestBody.fromFile(source));
        } catch (SdkException e) {
            throw new IllegalStateException("원본 저장 실패: " + key, e);
        }
    }

    @Override
    public InputStream open(String key) {
        try {
            return s3.getObject(GetObjectRequest.builder().bucket(bucket).key(key).build());
        } catch (NoSuchKeyException e) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "원본 파일이 없습니다.");
        }
    }

    /** S3 삭제는 없는 키여도 성공한다. */
    @Override
    public void delete(String key) {
        try {
            s3.deleteObject(DeleteObjectRequest.builder().bucket(bucket).key(key).build());
        } catch (SdkException e) {
            throw new IllegalStateException("원본 삭제 실패: " + key, e);
        }
    }

    private static Region requireRegion(String region) {
        if (region == null || region.isBlank()) {
            throw new IllegalStateException("S3_BUCKET을 쓰려면 AWS_REGION이 필요합니다.");
        }
        return Region.of(region);
    }
}
