将以下对话历史压缩为结构化对话状态。不要摘要，只提取关键状态。

只输出 JSON，不要 markdown 代码块标记，不要多余文字。

{
  "current_goal": "用户当前的核心目标",
  "decisions": ["已确定的决策1", "已确定的决策2"],
  "open_questions": ["待解决的问题1", "待解决的问题2"],
  "constraints": ["已知约束1", "已知约束2"]
}

对话：
{conversation}
