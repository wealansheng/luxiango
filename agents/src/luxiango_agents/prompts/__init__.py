"""四个 Agent 各用自己的职责提示词，只共享安全与人机交互规则。"""
from .analysis import ANALYSIS_PROMPT
from .answer import ANSWER_PROMPT
from .common import COMMON_PROMPT
from .integration import INTEGRATION_PROMPT
from .planning import PLANNING_PROMPT

AGENT_PROMPTS = {
    "analyze": ANALYSIS_PROMPT,
    "plan": PLANNING_PROMPT,
    "integrate": INTEGRATION_PROMPT,
    "answer": ANSWER_PROMPT,
}
