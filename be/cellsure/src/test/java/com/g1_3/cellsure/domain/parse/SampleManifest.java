package com.g1_3.cellsure.domain.parse;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.YearMonth;
import java.util.List;
import java.util.Optional;

/**
 * 합성 샘플 세트 폴더의 manifest.csv(AI/Data 11/15·16 세트 구조). CELLSURE_SAMPLE_DIR는 세트 폴더 하나(기준 세트 S02_연간60, S01은 11/23 폐기)를
 * 가리키고, 파일 이름·개수·경계 월·비교 기준 파일은 여기서 읽는다.
 */
record SampleManifest(List<Entry> entries) {

    /**
     * @param baseMonth 실적 마지막 월(파일 안 답안지 경계와 같다)
     * @param baselineFile 비교 기준 파일(직전 승인본). 첫 파일은 null
     */
    record Entry(String file, String organization, YearMonth baseMonth, int uploadOrder, String baselineFile) {
    }

    static SampleManifest read(Path sampleDir) throws IOException {
        List<String> lines = Files.readAllLines(sampleDir.resolve("manifest.csv"), StandardCharsets.UTF_8);
        List<String> header = List.of(lines.getFirst().replace("﻿", "").split(",", -1));
        // shortcut: 따옴표 안 쉼표를 처리하지 않는다. manifest 값에는 쉼표가 없다.
        return new SampleManifest(lines.stream().skip(1).filter(line -> !line.isBlank()).map(line -> {
            String[] v = line.split(",", -1);
            String baseline = v[header.indexOf("비교 기준 파일")];
            return new Entry(v[header.indexOf("파일명")], v[header.indexOf("조직")],
                    YearMonth.parse(v[header.indexOf("기준월")]), Integer.parseInt(v[header.indexOf("업로드 순서")]),
                    baseline.isEmpty() ? null : baseline);
        }).toList());
    }

    /** 업로드 순서대로(같은 원장의 앞 파일이 먼저 적재되게) */
    List<Entry> inUploadOrder() {
        return entries.stream()
                .sorted((a, b) -> a.uploadOrder() != b.uploadOrder() ? Integer.compare(a.uploadOrder(), b.uploadOrder())
                        : a.file().compareTo(b.file()))
                .toList();
    }

    Optional<Entry> firstWithBaseline() {
        return inUploadOrder().stream().filter(e -> e.baselineFile() != null).findFirst();
    }
}
