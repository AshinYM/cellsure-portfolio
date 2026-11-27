package com.g1_3.cellsure.global.storage;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnExpression;
import org.springframework.stereotype.Component;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/** 로컬 디렉터리에 원본을 둔다. 같은 키로 덮어쓰지 않는다(원본 불변, FR-M2-03). S3_BUCKET이 있으면 S3FileStorage를 쓴다. */
@Component
@ConditionalOnExpression("'${cellsure.storage.s3-bucket:}'.isBlank()")
public class LocalFileStorage implements FileStorage {

    private final Path root;

    public LocalFileStorage(@Value("${cellsure.storage.local-dir}") String root) {
        this.root = Path.of(root).toAbsolutePath().normalize();
    }

    @Override
    public void store(String key, byte[] content) {
        Path target = resolve(key);
        try {
            Files.createDirectories(target.getParent());
            Files.write(target, content, StandardOpenOption.CREATE_NEW);
        } catch (IOException e) {
            throw new UncheckedIOException("원본 저장 실패: " + key, e);
        }
    }

    /** 파일이 없을 때만 404다. 권한·디렉터리 같은 읽기 실패는 원인을 담아 서버 오류로 올린다(404로 숨기지 않는다). */
    @Override
    public InputStream open(String key) {
        try {
            return Files.newInputStream(resolve(key));
        } catch (NoSuchFileException e) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "원본 파일이 없습니다.");
        } catch (IOException e) {
            throw new UncheckedIOException("원본 읽기 실패: " + key, e);
        }
    }

    @Override
    public void delete(String key) {
        try {
            Files.deleteIfExists(resolve(key));
        } catch (IOException e) {
            throw new UncheckedIOException("원본 삭제 실패: " + key, e);
        }
    }

    /** 키가 보관 디렉터리 밖을 가리키지 못하게 막는다. */
    private Path resolve(String key) {
        Path target = root.resolve(key).normalize();
        if (!target.startsWith(root)) {
            throw new IllegalArgumentException("보관소 밖을 가리키는 키입니다: " + key);
        }
        return target;
    }
}
