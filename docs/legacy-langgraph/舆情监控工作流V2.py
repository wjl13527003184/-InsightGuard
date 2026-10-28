"""
LangGraph 教学版：校园舆情分析工作流

    START → collect → analyze →（按风险分路由）┬─ ≥70 → red_alert    ─┐
                                              ├─ 40~69 → orange_watch ─┼→ report → END
                                              └─ <40 → blue_report    ─┘

四个核心概念：
    1) State             共享状态
    2) Node              节点（一个函数一个工位）
    3) Edge              普通边 add_edge
    4) Conditional edge  条件边 add_conditional_edges

运行：
    python demo.py 食堂
"""

import sys
from typing import TypedDict

from langchain_core.messages import SystemMessage
from langchain_deepseek import ChatDeepSeek
from langgraph.graph import END, START, StateGraph

# ---------- 1. 模型 ----------
model = ChatDeepSeek(model="deepseek-flash", temperature=0)

# ---------- 2. 模拟数据库 ----------
data_list = [
    {"source": "校园墙", "content": "深大食堂各种收费，有虫", "likes": 860},
    {"source": "微博",   "content": "食堂涨价还减量，学校管管", "likes": 500},
    {"source": "贴吧",   "content": "后勤说过不涨价的，怎么又涨了", "likes": 89},
    {"source": "官方",   "content": "后勤：本周召开学生座谈会", "likes": 0},
]


def query_posts(keyword):
    """模拟按关键词查库"""
    return [item for item in data_list if keyword in item["content"]]

# ---------- 3. 共享状态 ----------


class State(TypedDict):
    topic: str        # 输入关键词
    posts: list       # 取到的数据
    score: int        # 风险分
    level: str        # 响应级别
    report: str       # 最终报告

# ---------- 4. 节点 ----------


def collect(state: State):
    """取数节点"""
    print(f"[collect] 查询关键词：{state['topic']}")
    posts = query_posts(state["topic"])
    print(f"[collect] 共 {len(posts)} 条")
    return {"posts": posts}


def analyze(state: State):
    """分析节点：让模型只输出一个风险分（教学简化）"""
    text = "\n".join(
        [f"来源:{p['source']}  内容:{p['content']}" for p in state["posts"]])

    prompt = f"""你是校园舆情分析助手。阅读下面的讨论，给出 0-100 的风险分。
    分数越高代表越需要重视（负面多、传播广、涉及安全或财产都要加分）。
    只输出一个整数，不要解释。

    {text}

    输出要求：
    - 只输出一个整数，不要解释。
    - 取值范围在 0-100。
    """
    response = model.invoke([SystemMessage(content=prompt)])
    score = int(response.content.strip())
    print(f"[analyze] 风险分 = {score}")
    return {"score": score}


def route(state: State):
    """条件边：按风险分决定走哪条路"""
    if state["score"] >= 70:
        return "red"
    if state["score"] >= 40:
        return "orange"
    return "blue"


def red_alert(state: State):
    print("[red_alert] 红色预警  发短信，没有处理处理5分钟发次")
    return {"level": "红色预警"}


def orange_watch(state: State):
    print("[orange_watch] 橙色关注  发邮件")
    return {"level": "橙色关注"}


def blue_report(state: State):
    print("[blue_report] 蓝色日报")
    return {"level": "蓝色日报"}


def report(state: State):
    """拼最终报告"""
    print("[report] 生成报告")
    return {
        "report": (
            f"===== 校园舆情报告 =====\n"
            f"主题：{state['topic']}\n"
            f"条数：{len(state['posts'])}\n"
            f"风险分：{state['score']}\n"
            f"级别：{state['level']}\n"
        )
    }


# ---------- 5. 组装图 ----------
builder = StateGraph(State)

builder.add_node("collect", collect)
builder.add_node("analyze", analyze)
builder.add_node("red_alert", red_alert)
builder.add_node("orange_watch", orange_watch)
builder.add_node("blue_report", blue_report)
builder.add_node("report", report)

builder.add_edge(START, "collect")
builder.add_edge("collect", "analyze")

builder.add_conditional_edges(
    "analyze",
    route,
    {"red": "red_alert", "orange": "orange_watch", "blue": "blue_report"},
)

builder.add_edge("red_alert", "report")
builder.add_edge("orange_watch", "report")
builder.add_edge("blue_report", "report")
builder.add_edge("report", END)

app = builder.compile()

# ---------- 6. 运行 ----------
if __name__ == "__main__":
    topic = sys.argv[1] if len(sys.argv) > 1 else "深大食堂"
    result = app.invoke({
        "topic": topic,
        "posts": [],
        "score": 0,
        "level": "",
        "report": "",
    })
    print("\n" + result["report"])
