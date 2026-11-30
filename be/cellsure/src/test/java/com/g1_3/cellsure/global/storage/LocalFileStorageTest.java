package com.g1_3.cellsure.global.storage;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.junit.jupiter.api.Assumptions.assumeFalse;

import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

class LocalFileStorageTest {

    @TempDir
    Path uploads;

    @TempDir
    Path root;

    @Test
    void 저장한_원본을_같은_키로_다시_읽고_지울_수_있다() throws Exception {
        LocalFileStorage storage = new LocalFileStorage(root.toString());

        storage.store("ledgers/10/a.xlsx", write(uploads, new byte[] {1, 2, 3}));
        try (InputStream in = storage.open("ledgers/10/a.xlsx")) {
            assertThat(in.readAllBytes()).containsExactly(1, 2, 3);
        }
        storage.delete("ledgers/10/a.xlsx");

        assertThat(Files.exists(root.resolve("ledgers/10/a.xlsx"))).isFalse();
    }

    @Test
    void 같은_키로_덮어쓰지_않는다() {
        LocalFileStorage storage = new LocalFileStorage(root.toString());
        storage.store("a.xlsx", write(uploads, new byte[] {1}));

        assertThatThrownBy(() -> storage.store("a.xlsx", write(uploads, new byte[] {2}))).isInstanceOf(UncheckedIOException.class);
    }

    @Test
    void 없는_원본을_열면_404다() {
        LocalFileStorage storage = new LocalFileStorage(root.toString());

        assertThatThrownBy(() -> storage.open("ledgers/10/none.xlsx"))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.NOT_FOUND));
    }

    /** 파일이 없는 게 아니라 읽기 자체가 실패하면(권한 등) 404로 숨기지 않고 원인과 함께 서버 오류로 올린다. */
    @Test
    void 원본이_있지만_읽을_수_없으면_404가_아니라_원인을_담은_입출력_오류다() throws Exception {
        LocalFileStorage storage = new LocalFileStorage(root.toString());
        storage.store("ledgers/10/locked.xlsx", write(uploads, new byte[] {1}));
        Path locked = root.resolve("ledgers/10/locked.xlsx");
        Files.setPosixFilePermissions(locked, PosixFilePermissions.fromString("---------"));
        // root로 돌면 권한과 관계없이 읽히므로 이 시험은 의미가 없다.
        assumeFalse(Files.isReadable(locked), "권한으로 읽기를 막을 수 없는 환경");

        assertThatThrownBy(() -> storage.open("ledgers/10/locked.xlsx"))
                .isInstanceOf(UncheckedIOException.class)
                .hasCauseInstanceOf(java.io.IOException.class);
    }

    @Test
    void 보관_디렉터리_밖을_가리키는_키는_거부한다() {
        LocalFileStorage storage = new LocalFileStorage(root.toString());

        assertThatThrownBy(() -> storage.store("../escape.xlsx", write(uploads, new byte[] {1})))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
