package com.g1_3.cellsure.domain.parse.service;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Locale;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 업로드한 파일을 보관하기 전에 확장자와 내용 형식이 맞는지 본다(CELL-76, FR-M1-12). 맞지 않으면 받지 않고 이유를 알린다.
 * 손상된 xlsx(zip이지만 열리지 않음)는 파서가 열 때 거부한다.
 * .xlsb는 변환 방식이 정해지지 않아 받지 않는다(Q-C5, Q-I1).
 */
public final class WorkbookFileCheck {

    public static final String EXTENSION = ".xlsx";
    /** xlsx는 zip 컨테이너다. */
    private static final byte[] ZIP_SIGNATURE = {0x50, 0x4B, 0x03, 0x04};
    /** 구형 .xls와 암호가 걸린 Office 파일은 OLE2 컨테이너다. */
    private static final byte[] OLE2_SIGNATURE = {(byte) 0xD0, (byte) 0xCF, 0x11, (byte) 0xE0, (byte) 0xA1,
            (byte) 0xB1, 0x1A, (byte) 0xE1};

    private WorkbookFileCheck() {
    }

    public static void check(String originalName, Path file) {
        try (InputStream input = Files.newInputStream(file)) {
            checkHeader(originalName, input.readNBytes(OLE2_SIGNATURE.length));
        } catch (IOException e) {
            throw unreadable("파일 내용을 읽을 수 없습니다.");
        }
    }

    private static void checkHeader(String originalName, byte[] content) {
        if (content.length == 0) {
            throw unreadable("빈 파일입니다.");
        }
        if (originalName == null || !originalName.toLowerCase(Locale.ROOT).endsWith(EXTENSION)) {
            throw unreadable("xlsx 파일만 받습니다.");
        }
        if (startsWith(content, ZIP_SIGNATURE)) {
            return;
        }
        if (startsWith(content, OLE2_SIGNATURE)) {
            throw unreadable("확장자와 내용이 다릅니다. 구형 xls이거나 암호가 걸린 파일입니다.");
        }
        throw unreadable("엑셀 파일이 아닙니다.");
    }

    private static boolean startsWith(byte[] content, byte[] signature) {
        return content.length >= signature.length
                && Arrays.equals(content, 0, signature.length, signature, 0, signature.length);
    }

    private static BusinessException unreadable(String reason) {
        return new BusinessException(ErrorCode.UNREADABLE_FILE, ErrorCode.UNREADABLE_FILE.defaultMessage() + " " + reason);
    }
}
