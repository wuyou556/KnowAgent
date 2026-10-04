"""
快速测试 LLM Parser 功能的脚本
运行方式: python -m backend.scripts.test_parser
"""
import asyncio
import sys
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from backend.app.utils.llm_parser import KnowledgeParser

SAMPLE_MARKDOWN = """
# Python 列表基础

## 列表创建
Python 中可以使用方括号 `[]` 来创建列表。

### 空列表
创建一个空列表：`my_list = []`

### 带初始值的列表
创建带初始值的列表：`my_list = [1, 2, 3]`

## 列表操作
列表支持多种操作方法。

### append 方法
`append()` 方法用于在列表末尾添加元素。例如：`my_list.append(4)` 会将 4 添加到列表末尾。

### extend 方法
`extend()` 方法用于将另一个列表的所有元素添加到当前列表。例如：`my_list.extend([5, 6])` 会添加 5 和 6。
"""


async def main():
    print("=== 开始测试 LLM 知识点拆分 ===\n")

    parser = KnowledgeParser()

    try:
        print("📝 正在调用 DeepSeek API 拆分知识点...\n")
        result = await parser.parse_markdown(SAMPLE_MARKDOWN)

        print("✅ 拆分成功！\n")
        print("=== 拆分结果 ===\n")

        for i, major in enumerate(result.major_points, 1):
            print(f"{i}. [Level 1] {major.full_title}")
            print(f"   子知识点数: {len(major.children)}\n")

            for j, sub in enumerate(major.children, 1):
                print(f"   {i}.{j} [Level 2] {sub.full_title}")
                print(f"        内容点数: {len(sub.children)}\n")

                for k, content in enumerate(sub.children, 1):
                    print(f"        {i}.{j}.{k} [Level 3] {content.full_title}")
                    print(f"             内容: {content.content[:80]}...")
                    print()

        print("\n=== 统计信息 ===")
        total_major = len(result.major_points)
        total_sub = sum(len(m.children) for m in result.major_points)
        total_content = sum(len(s.children) for m in result.major_points for s in m.children)

        print(f"大知识点: {total_major}")
        print(f"子知识点: {total_sub}")
        print(f"内容点: {total_content}")
        print(f"总计: {total_major + total_sub + total_content} 个知识点")

    except Exception as e:
        print(f"❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
