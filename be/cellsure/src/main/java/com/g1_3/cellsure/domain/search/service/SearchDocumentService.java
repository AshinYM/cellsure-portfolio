package com.g1_3.cellsure.domain.search.service;

import java.time.LocalDate;
import java.time.YearMonth;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.g1_3.cellsure.domain.gap.service.GapAnalysisService;
import com.g1_3.cellsure.domain.reason.dto.ReasonView;
import com.g1_3.cellsure.domain.reason.entity.GapReason;
import com.g1_3.cellsure.domain.reason.repository.GapReasonRepository;
import com.g1_3.cellsure.domain.reason.service.ReasonViewAssembler;
import com.g1_3.cellsure.domain.search.dto.PendingSearchDocument;
import com.g1_3.cellsure.domain.search.dto.SearchDocumentWrite;
import com.g1_3.cellsure.domain.search.dto.SimilarReasonRequest;
import com.g1_3.cellsure.domain.search.dto.SimilarReasonResponse;
import com.g1_3.cellsure.domain.search.repository.SearchDocumentRepository;
import com.g1_3.cellsure.domain.search.repository.SearchDocumentRepository.SimilarRow;
import com.g1_3.cellsure.domain.user.service.UserQueryService;
import com.g1_3.cellsure.global.error.BusinessException;
import com.g1_3.cellsure.global.error.ErrorCode;

/**
 * 소명 검색 문서(RAG 2단계 12/4, WBS 4.6.1, FR-M6-03).
 * - 적재: 색인 작업(AX)이 pending으로 받아 임베딩을 만들고 save로 돌려준다. 승인된 버전의 최신 제출 원문만(승인본 기본)
 * - 검색: 경영기획만(API-GP-06과 같은 열람 범위). pgvector가 없으면 503(VECTOR_SEARCH_UNAVAILABLE)
 * 벡터 차원은 1,536으로 고정한다(pgvector 색인 한도 2,000 안, 임베딩 API의 dimensions로 줄인다).
 */
@Service
@Transactional(readOnly = true)
public class SearchDocumentService {

    public static final int DIMENSIONS = 1536;
    static final int MAX_PENDING = 200;
    static final int MAX_SAVE = 200;
    static final int DEFAULT_RESULTS = 5;
    static final int MAX_RESULTS = 20;
    static final int MAX_VERSION_LENGTH = 100;
    static final String SOURCE_KIND = "ORIGINAL";

    private final SearchDocumentRepository repository;
    private final GapReasonRepository gapReasonRepository;
    private final ReasonViewAssembler reasonViewAssembler;
    private final UserQueryService userQueryService;

    public SearchDocumentService(SearchDocumentRepository repository, GapReasonRepository gapReasonRepository,
            ReasonViewAssembler reasonViewAssembler, UserQueryService userQueryService) {
        this.repository = repository;
        this.gapReasonRepository = gapReasonRepository;
        this.reasonViewAssembler = reasonViewAssembler;
        this.userQueryService = userQueryService;
    }

    public List<PendingSearchDocument> pending(String embeddingVersion, Integer limit) {
        int size = limit == null ? MAX_PENDING : limit;
        if (size < 1 || size > MAX_PENDING) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "limit은 1~" + MAX_PENDING + "입니다.");
        }
        return List.copyOf(repository.findPending(requireVersion(embeddingVersion), size));
    }

    /** 한 건이라도 맞지 않으면 모두 저장하지 않는다(트랜잭션). 반환은 저장한 건수 */
    @Transactional
    public int save(List<SearchDocumentWrite> writes) {
        if (writes == null || writes.isEmpty() || writes.size() > MAX_SAVE) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "저장할 임베딩은 1~" + MAX_SAVE + "건입니다.");
        }
        writes.forEach(this::saveOne);
        return writes.size();
    }

    private void saveOne(SearchDocumentWrite write) {
        String version = requireVersion(write.embeddingVersion());
        String vector = vectorLiteral(write.embedding());
        if (write.reasonRevisionId() == null) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "reason_revision_id가 필요합니다.");
        }
        PendingSearchDocument current = repository.findIndexable(write.reasonRevisionId())
                .orElseThrow(() -> new BusinessException(ErrorCode.CONFLICT, "더 이상 적재 대상이 아닌 소명 개정입니다."));
        if (!current.contentSha256().equals(write.contentSha256())) {
            throw new BusinessException(ErrorCode.CONFLICT, "임베딩한 뒤 소명 본문이 바뀌었습니다. 다시 받아 주세요.");
        }
        String key = documentKey(write.reasonRevisionId(), version);
        repository.upsertDocument(write.reasonRevisionId(), current.approvalReviewEventId(), key, version);
        repository.upsertVector(key, vector);
    }

    public List<SimilarReasonResponse> similar(long actorId, SimilarReasonRequest request) {
        userQueryService.requirePlanner(actorId);
        String vector = vectorLiteral(request.embedding());
        String version = requireVersion(request.embeddingVersion());
        int limit = request.limit() == null ? DEFAULT_RESULTS : request.limit();
        if (limit < 1 || limit > MAX_RESULTS) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "limit은 1~" + MAX_RESULTS + "입니다.");
        }
        LocalDate from = monthStart(request.periodFrom());
        LocalDate to = monthStart(request.periodTo());
        List<Long> organizationIds = organizationFilter(request.organizationId(), request.organizationIds());
        List<String> accountKeys = accountFilter(request.accountKeys());
        if (!repository.vectorAvailable()) {
            throw new BusinessException(ErrorCode.VECTOR_SEARCH_UNAVAILABLE);
        }
        List<SimilarRow> rows = repository.findSimilar(vector, version, from, to, organizationIds, accountKeys, limit);
        return withViews(rows);
    }

    /**
     * 조직 필터. 단건과 목록을 합쳐 중복을 없앤다. 둘 다 없으면 null(필터 없음).
     * 목록을 줬는데 비어 있으면 단건이 함께 있어도 400으로 거절한다(Fail-Closed). 거를 조직이 없다는 뜻을
     * 조용히 무시해 단건만 적용하거나 전체 조직을 열지 않는다. 거르지 않으려면 필드를 빼야 한다.
     */
    public static List<Long> organizationFilter(Long single, List<Long> many) {
        if (many != null && many.stream().anyMatch(Objects::isNull)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "organization_ids에 빈 값이 있습니다.");
        }
        if (many != null && many.isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "organization_ids가 비어 있습니다. 조직을 거르지 않으려면 필드를 빼 주세요.");
        }
        if (single == null && many == null) {
            return null;
        }
        return java.util.stream.Stream.concat(java.util.stream.Stream.ofNullable(single),
                many == null ? java.util.stream.Stream.<Long>empty() : many.stream()).distinct().toList();
    }

    /** 계정 필터. 없으면 null(필터 없음). 빈 목록·빈 키는 모두 닫히지 않게 400으로 거절한다(Fail-Closed). */
    public static List<String> accountFilter(List<String> keys) {
        if (keys == null) {
            return null;
        }
        if (keys.isEmpty()) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST,
                    "account_keys가 비어 있습니다. 계정을 거르지 않으려면 필드를 빼 주세요.");
        }
        List<String> trimmed = keys.stream().map(k -> k == null ? "" : k.strip()).toList();
        if (trimmed.stream().anyMatch(String::isEmpty)) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "account_keys에 빈 값이 있습니다.");
        }
        return trimmed.stream().distinct().toList();
    }

    /** 순위는 rows 그대로 두고, 소명 모양(ReasonView)은 소명 모아 보기와 같은 조립기로 만든다 */
    private List<SimilarReasonResponse> withViews(List<SimilarRow> rows) {
        if (rows.isEmpty()) {
            return List.of();
        }
        List<GapReason> reasons = gapReasonRepository.findAllById(rows.stream().map(SimilarRow::gapReasonId).toList())
                .stream().sorted(Comparator.comparing(GapReason::getId)).toList();
        Map<Long, ReasonView> views = reasonViewAssembler.views(reasons).stream()
                .collect(Collectors.toMap(v -> v.reason().gapReasonId(), Function.identity()));
        return rows.stream().map(row -> new SimilarReasonResponse(row.score(), row.searchDocumentId(),
                row.collectionCycleId(), row.collectionMonth(), row.organizationId(), row.organizationName(),
                views.get(row.gapReasonId()))).toList();
    }

    static String documentKey(long reasonRevisionId, String embeddingVersion) {
        return SOURCE_KIND + ":" + reasonRevisionId + ":" + embeddingVersion;
    }

    private static String requireVersion(String version) {
        if (version == null || version.isBlank() || version.length() > MAX_VERSION_LENGTH) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "embedding_version이 필요합니다(100자 이내).");
        }
        return version;
    }

    /** '{0.1,…}' 꼴(real[] 글). 검색 SQL은 real[]로 읽은 뒤 vector로 바꾼다(pgvector는 '[…]'만 직접 받는다) */
    static String vectorLiteral(List<Float> embedding) {
        if (embedding == null || embedding.size() != DIMENSIONS) {
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "임베딩은 " + DIMENSIONS + "차원이어야 합니다.");
        }
        boolean allZero = true;
        StringBuilder out = new StringBuilder(DIMENSIONS * 10).append('{');
        for (int i = 0; i < embedding.size(); i++) {
            Float value = embedding.get(i);
            if (value == null || value.isNaN() || value.isInfinite()) {
                throw new BusinessException(ErrorCode.INVALID_REQUEST, "임베딩 값은 유한한 숫자여야 합니다.");
            }
            allZero &= value == 0f;
            out.append(i == 0 ? "" : ",").append(value);
        }
        if (allZero) {
            // 영벡터는 pgvector 코사인 거리가 NaN이 되어 순위가 무의미하다
            throw new BusinessException(ErrorCode.INVALID_REQUEST, "임베딩은 모두 0일 수 없습니다.");
        }
        return out.append('}').toString();
    }

    private static LocalDate monthStart(String month) {
        YearMonth parsed = GapAnalysisService.parseMonth(month);
        return parsed == null ? null : parsed.atDay(1);
    }
}
