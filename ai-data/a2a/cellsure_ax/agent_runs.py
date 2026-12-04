"""API-AX-10·11: BE의 실행 요청을 가져와 실행하고 결과를 남긴다."""

import asyncio
import os
from collections import OrderedDict
from urllib.error import URLError
from urllib.parse import urlencode

from . import obs, run_executors
from .cellsure_api import BASE_URL, ApiError, ServiceKeyApi

MAX_ATTEMPTS = 3
MAX_HISTORY_TURNS = 6
MAX_REPLY_CHARS = run_executors.MAX_REPLY_CHARS
CACHED_RUNS = 128
LOCK_SECONDS = 300
EXECUTION_TIMEOUT = 90
POLL_SECONDS = 2


class AgentRunApi(ServiceKeyApi):
    def __init__(self, service_key, base_url=BASE_URL):
        if not service_key:
            raise SystemExit("AX_RUN_SERVICE_KEY가 필요합니다.")
        super().__init__(service_key, base_url)

    def queue(self, limit):
        return self._send("GET", "/agent-runs/queue?" + urlencode({"limit": limit}))

    def result(self, run_id, body):
        if not str(run_id).isascii() or not str(run_id).isdigit():
            raise ValueError("잘못된 실행 ID")
        return self._send("POST", f"/agent-runs/{run_id}/result", body)


def empty_counts():
    return dict.fromkeys(("SUCCEEDED", "FAILED", "RETRY", "CONFLICT", "UNREPORTED"), 0)


def _failure(code, message):
    return {"status": "FAILED", "error_code": code, "error_message": message}


def _log(message):
    obs.log("run-worker", "worker", message=message)


def _leaves(error):
    if isinstance(error, BaseExceptionGroup):
        for inner in error.exceptions:
            yield from _leaves(inner)
    else:
        yield error


def model_rejected(error):
    """외부 모델이 요청 자체를 거절(400)했으면 그 코드. 다시 보내도 같으므로 재시도하지 않는다(QA A-1, 12/4:
    리포트 초안이 context_length_exceeded로 5분 간격 재시도 끝에 10분 뒤 AGENT_UNAVAILABLE로 끝났다)."""
    for leaf in _leaves(error):
        if getattr(leaf, "status_code", None) == 400:
            return getattr(leaf, "code", None) or "invalid_request"
    return None


MODEL_REJECTED = {
    "context_length_exceeded": ("AGENT_INPUT_TOO_LARGE",
                                "Agent가 읽을 자료가 너무 많아 답을 만들지 못했습니다. 조직·버전·계정을 좁혀 다시 요청해 주세요."),
}
MODEL_REJECTED_DEFAULT = ("AGENT_REQUEST_REJECTED", "Agent가 요청을 처리하지 못했습니다. 질문을 바꿔 다시 요청해 주세요.")


class RunWorker:
    def __init__(self, api, execute, timeout=EXECUTION_TIMEOUT, log=_log):
        self.api, self.execute, self.timeout, self.log = api, execute, timeout, log
        self.completed = OrderedDict()

    def history(self, run):
        turns = run.get("history", [])
        if not isinstance(turns, list) or (run.get("parent_agent_run_id") and not turns):
            raise run_executors.RunRejected(
                "HISTORY_UNAVAILABLE", "이전 대화를 불러올 수 없습니다. 다른 버전으로 바꿨다면 필요한 사실을 다시 적어 주세요. "
                "현재 버전 또는 회차에서 부모 실행 없이 새 요청을 시작해 주세요.")
        history = []
        for turn in turns[-MAX_HISTORY_TURNS:]:
            if not isinstance(turn, dict) or not isinstance(turn.get("message"), str):
                raise run_executors.RunRejected("INVALID_RUN", "이전 대화 형식이 올바르지 않습니다.")
            reply = turn.get("reply_text")
            if reply is not None and not isinstance(reply, str):
                raise run_executors.RunRejected("INVALID_RUN", "이전 대화 형식이 올바르지 않습니다.")
            history.append((turn["message"], reply))
        return history

    async def execute_one(self, run, timeout):
        writes = run.get("agent_run_kind") in ("DRAFT_REASON", "REVISE_REASON", "REVIEW_REASONS", "REVIEW_AGGREGATE")
        # 응답 유실·워커 재시작 뒤에는 제안 생성 여부를 알 수 없어 쓰기 실행을 다시 하지 않는다.
        if writes and run["attempt_count"] > 1:
            return _failure("PROPOSAL_OUTCOME_UNCERTAIN", "이전 실행이 중단됐습니다. 확인 대기 제안을 먼저 확인해 주세요.")
        try:
            history = self.history(run)
            output = await asyncio.wait_for(self.execute(run, history), timeout)
        except run_executors.RunRejected as error:
            return _failure(error.code, error.message)
        except ApiError as error:
            if error.status < 500 and error.status != 429:
                return _failure(error.code, "요청을 처리할 권한 또는 대상 정보를 확인해 주세요.")
            self.log(f"실행 API 일시 오류 {error.status}")
        except Exception as error:
            rejected = model_rejected(error)
            self.log(f"실행 일시 오류 {type(error).__name__}" + (f" (모델 거절 {rejected})" if rejected else ""))
            if rejected and not writes:
                return _failure(*MODEL_REJECTED.get(rejected, MODEL_REJECTED_DEFAULT))
        else:
            return {"status": "SUCCEEDED", "reply_text": output["reply_text"][:MAX_REPLY_CHARS],
                    "agent_proposal_ids": output["agent_proposal_ids"]}
        if writes:
            return _failure("PROPOSAL_OUTCOME_UNCERTAIN", "실행이 중단됐습니다. 확인 대기 제안을 먼저 확인해 주세요.")
        if run["attempt_count"] >= MAX_ATTEMPTS:
            return _failure("AGENT_UNAVAILABLE", "Agent에 연결하지 못했습니다. 잠시 뒤 다시 요청해 주세요.")
        return None

    async def finish(self, run, timeout):
        run_id = str(run["agent_run_id"])
        key = (str(run["requester_app_user_id"]), run_id)
        body = self.completed.get(key)
        if body is None:
            body = await self.execute_one(run, timeout)
        if body is None:
            return "RETRY"
        self.completed[key] = body
        self.completed.move_to_end(key)
        if len(self.completed) > CACHED_RUNS:
            self.completed.popitem(last=False)
        try:
            await asyncio.to_thread(self.api.result, run_id, {**body, "attempt_count": run["attempt_count"]})
        except ApiError as error:
            self.log(f"실행 {run_id} 결과 기록 {error.status}")
            return "CONFLICT" if error.status == 409 else "UNREPORTED"
        except (URLError, TimeoutError, ValueError) as error:
            self.log(f"실행 {run_id} 결과 기록 {type(error).__name__}")
            return "UNREPORTED"
        return body["status"]

    async def run_once(self, limit=1):
        counts = empty_counts()
        clock = asyncio.get_running_loop().time
        deadline = clock() + LOCK_SECONDS - self.api_timeout
        for run in await asyncio.to_thread(self.api.queue, limit):
            remaining = deadline - clock()
            if remaining <= 0:
                counts["RETRY"] += 1
                continue
            counts[await self.finish(run, min(self.timeout, remaining))] += 1
        return counts

    @property
    def api_timeout(self):
        return getattr(self.api, "timeout", 20)


def build_worker():
    if not os.environ.get("CELLSURE_SERVICE_KEY"):
        raise SystemExit("CELLSURE_SERVICE_KEY가 필요합니다.")
    api = AgentRunApi(os.environ.get("AX_RUN_SERVICE_KEY"), os.environ.get("CELLSURE_API", BASE_URL))
    return RunWorker(api, run_executors.execute)


async def poll(worker):
    while True:
        try:
            await worker.run_once()
        except (ApiError, URLError, TimeoutError, ValueError) as error:
            _log(f"실행 큐를 읽지 못했습니다 ({type(error).__name__})")
        await asyncio.sleep(POLL_SECONDS)


async def main():
    """실행 워커. AX_SEARCH_INDEX=on이면 검색 문서 색인 작업(RAG 12/4)도 같은 프로세스에서 돌린다."""
    from . import search_index
    tasks = [poll(build_worker())]
    if search_index.enabled():
        tasks.append(search_index.loop(search_index.build_indexer()))
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
