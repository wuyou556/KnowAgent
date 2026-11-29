# 函数基础

## 1. 定义

```python
def 函数名(参数列表):
    """
    函数注释
    :param 参数1: 参数注释
    :param 参数2: 参数注释
    :return: 返回值注释
    """
    函数体
    return 返回值
```

- 使用 `help(函数名)` 查看函数文档。

## 2. 参数传递方式

- 位置传参
- 关键字传参：`键=值`
- 位置参数在前，关键字参数在后
- 不定长参数：
  - `*args` 接收位置参数，类型为元组
  - `**kwargs` 接收关键字参数，类型为字典

## 3. 匿名函数

```python
lambda 参数列表: 表达式
```

## 4. 类型注解

```python
def foo(x: int, y: str) -> bool:
    return True
```

# 模块

## 1. 定义

- 一个 `.py` 文件就是一个模块。

## 2. 导入语法

```python
import 模块名
import 模块名 as 别名
from 模块名 import 功能名
from 模块名 import 功能名 as 别名
from 模块名 import *
```

## 3. 模块内置变量

- `__name__`：当前模块名称；直接运行模块时，值为 `"__main__"`
- `__all__`：指定 `from 模块名 import *` 导入时可导入的成员。
  - 示例：`__all__ = ["fun1", "fun2", "变量"]`

# 包

- 包本质上是一个文件夹，包含多个模块。
- 包目录下需要包含 `__init__.py` 文件，该文件也可以作为模块使用。

## 1. 导入语法

```python
import 包名.模块名
from 包名 import 模块名
from 包名.模块名 import 功能名
from 包名 import *
```

## 2. 命名空间与作用域

- 局部变量：函数或代码块内部定义，仅在内部可见。
- 全局变量：模块级定义，可在模块内访问。
- 内置变量：Python 内置命名空间，如 `__name__`、`__file__`。

## 3. 函数常见用法

- 默认参数：`def foo(x, y=10)`
- 可变参数：`def foo(*args, **kwargs)`
- 关键字-only 参数：`def foo(*, x, y)`
- 位置-only 参数：`def foo(x, /, y)`

## 4. 模块查找顺序（`sys.path`）

- 当前目录
- `PYTHONPATH` 环境变量目录
- 标准库目录
- 第三方包安装目录

## 5. 包与模块组织

- `__init__.py` 用于标识包，也可在其中导入子模块或定义包级变量。
- 子包目录结构示例：`包/子包/__init__.py`
- 相对导入示例：
  - `from . import 模块`
  - `from ..子包 import 模块`

## 6. 模块最佳实践

- 避免使用 `from 模块 import *`
- 将可执行代码放入：

```python
if __name__ == "__main__":
    # 执行代码
```

- 模块应保持单一职责，功能划分清晰。

## 7. 模块与包调试

- 查看模块路径：

```python
import sys
print(sys.path)
```

- 查看模块源码：

```python
import inspect
print(inspect.getsource(模块名))
```
