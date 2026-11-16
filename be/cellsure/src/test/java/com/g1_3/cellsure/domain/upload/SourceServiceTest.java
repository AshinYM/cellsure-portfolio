package com.g1_3.cellsure.domain.upload;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.io.ByteArrayInputStream;
import java.time.OffsetDateTime;
import java.util.Optional;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.test.util.ReflectionTestUtils;

import com.g1_3.cellsure.domain.upload.service.SourceService;
import com.g1_3.cellsure.domain.upload.service.SourceService.SourceFile;
import com.g1_3.cellsure.domain.version.entity.DocumentVersion;
import com.g1_3.cellsure.domain.version.entity.FileAsset;
import com.g1_3.cellsure.domain.version.entity.WorkflowStatus;
import com.g1_3.cellsure.domain.version.repository.DocumentVersionRepository;
import com.g1_3.cellsure.domain.version.repository.FileAssetRepository;
import com.g1_3.cellsure.domain.version.service.VersionAccessService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;
import com.g1_3.cellsure.global.storage.FileStorage;

@ExtendWith(MockitoExtension.class)
class SourceServiceTest {

    static final OffsetDateTime AT = OffsetDateTime.parse("2026-11-16T09:00:00+09:00");

    @Mock VersionAccessService versionAccessService;
    @Mock DocumentVersionRepository documentVersionRepository;
    @Mock FileAssetRepository fileAssetRepository;
    @Mock FileStorage fileStorage;
    @InjectMocks SourceService service;

    @Test
    void 볼_수_있는_버전이면_원본_이름과_내용을_돌려준다() throws Exception {
        DocumentVersion version = DocumentVersion.create(10L, 900L, null, 1, null, null, "", null,
                WorkflowStatus.PENDING_REVIEW, 7L, AT);
        given(documentVersionRepository.findById(23L)).willReturn(Optional.of(version));
        FileAsset asset = FileAsset.create("ledgers/10/a.xlsx", "ORG-A_3월.xlsx", "XLSX", "h", 3, "SYNTHETIC", 7L, AT);
        ReflectionTestUtils.setField(asset, "id", 900L);
        given(fileAssetRepository.findById(900L)).willReturn(Optional.of(asset));
        given(fileStorage.open("ledgers/10/a.xlsx")).willReturn(new ByteArrayInputStream(new byte[] {1, 2, 3}));

        SourceFile file = service.source(7L, 23L);

        verify(versionAccessService).requireVersion(7L, 23L);
        assertThat(file.originalName()).isEqualTo("ORG-A_3월.xlsx");
        assertThat(file.content()).containsExactly(1, 2, 3);
    }

    @Test
    void 볼_수_없는_버전이면_원본을_열지_않는다() {
        willThrow(new BusinessException(ErrorCode.FORBIDDEN)).given(versionAccessService).requireVersion(7L, 23L);

        assertThatThrownBy(() -> service.source(7L, 23L))
                .isInstanceOfSatisfying(BusinessException.class,
                        e -> assertThat(e.getErrorCode()).isEqualTo(ErrorCode.FORBIDDEN));
        verify(fileStorage, never()).open(org.mockito.ArgumentMatchers.any());
    }
}
