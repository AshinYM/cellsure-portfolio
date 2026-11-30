package com.g1_3.cellsure.domain.parse.service;

import static com.g1_3.cellsure.domain.upload.UploadTestFiles.write;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.nio.charset.StandardCharsets;
import java.nio.file.Path;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/** CELL-76: 읽을 수 없는 파일은 받지 않고 이유를 알린다(FR-M1-12). */
class WorkbookFileCheckTest {

    @TempDir
    Path uploads;

    static final byte[] ZIP = {0x50, 0x4B, 0x03, 0x04, 0x14, 0x00};
    static final byte[] OLE2 = {(byte) 0xD0, (byte) 0xCF, 0x11, (byte) 0xE0, (byte) 0xA1, (byte) 0xB1, 0x1A,
            (byte) 0xE1};

    @Test
    void xlsx_이름에_zip_내용이면_통과한다() {
        assertThatCode(() -> WorkbookFileCheck.check("조직A_회신.XLSX", write(uploads, ZIP))).doesNotThrowAnyException();
    }

    @Test
    void 빈_파일은_거부한다() {
        assertRejected("조직A.xlsx", new byte[0], "빈 파일");
    }

    @Test
    void xlsx가_아닌_확장자는_거부한다() {
        assertRejected("조직A.xlsb", ZIP, "xlsx 파일만");
        assertRejected("조직A", ZIP, "xlsx 파일만");
        assertRejected(null, ZIP, "xlsx 파일만");
    }

    @Test
    void 확장자는_xlsx인데_구형_엑셀_내용이면_확장자_불일치로_거부한다() {
        assertRejected("매출분류코드.xlsx", OLE2, "확장자와 내용이 다릅니다");
    }

    @Test
    void 확장자는_xlsx인데_엑셀이_아닌_내용이면_거부한다() {
        assertRejected("조직A.xlsx", "not excel".getBytes(StandardCharsets.UTF_8), "엑셀 파일이 아닙니다");
    }

    private void assertRejected(String name, byte[] content, String reason) {
        assertThatThrownBy(() -> WorkbookFileCheck.check(name, write(uploads, content)))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.UNREADABLE_FILE))
                .hasMessageContaining(reason);
    }
}
