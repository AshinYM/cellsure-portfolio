package com.g1_3.cellsure.global.storage;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class LocalFileStorageTest {

    @TempDir
    Path root;

    @Test
    void 저장한_원본을_같은_키로_다시_읽고_지울_수_있다() throws Exception {
        LocalFileStorage storage = new LocalFileStorage(root.toString());

        storage.store("ledgers/10/a.xlsx", new byte[] {1, 2, 3});
        try (InputStream in = storage.open("ledgers/10/a.xlsx")) {
            assertThat(in.readAllBytes()).containsExactly(1, 2, 3);
        }
        storage.delete("ledgers/10/a.xlsx");

        assertThat(Files.exists(root.resolve("ledgers/10/a.xlsx"))).isFalse();
    }

    @Test
    void 같은_키로_덮어쓰지_않는다() {
        LocalFileStorage storage = new LocalFileStorage(root.toString());
        storage.store("a.xlsx", new byte[] {1});

        assertThatThrownBy(() -> storage.store("a.xlsx", new byte[] {2})).isInstanceOf(UncheckedIOException.class);
    }

    @Test
    void 보관_디렉터리_밖을_가리키는_키는_거부한다() {
        LocalFileStorage storage = new LocalFileStorage(root.toString());

        assertThatThrownBy(() -> storage.store("../escape.xlsx", new byte[] {1}))
                .isInstanceOf(IllegalArgumentException.class);
    }
}
