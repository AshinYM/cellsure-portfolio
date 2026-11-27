"""6장: Agent 실행 엔진 고르기. AX_ENGINE=handmade(기본, 2·3장 직접 구현) | sdk(OpenAI Agents SDK). 기본값은 llm.py 한 곳.

기능 Agent(review·revise)는 엔진을 모른다. 같은 지침·도구·가드레일을 두 엔진에 주고 평가(10장)로 비교한다.
"""

from . import llm


async def run(*args, **kwargs):
    if llm.engine_name() == "sdk":
        from . import sdk_agent
        return await sdk_agent.run(*args, **kwargs)
    from . import step03_mcp_agent
    return await step03_mcp_agent.run(*args, **kwargs)
