package com.g1_3.cellsure.domain.upload;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;

public final class UploadTestFiles {

    private UploadTestFiles() {
    }

    public static Path write(Path directory, byte[] bytes) {
        try {
            return Files.write(Files.createTempFile(directory, "workbook-", ".xlsx"), bytes);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }
}
