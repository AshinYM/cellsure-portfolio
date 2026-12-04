package com.g1_3.cellsure.domain.search.dto;

import java.util.List;

/** 색인 작업이 만든 임베딩 묶음(1~200건). 한 건이라도 맞지 않으면 모두 저장하지 않는다. */
public record SearchDocumentSaveRequest(List<SearchDocumentWrite> documents) {

    public SearchDocumentSaveRequest {
        documents = documents == null ? null : List.copyOf(documents);
    }
}
