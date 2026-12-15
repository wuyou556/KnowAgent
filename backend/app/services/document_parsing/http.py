"""解析服务响应体读取上限。"""

import httpx


class ResponseLimitError(ValueError):
    """响应体超过读取预算。"""


async def read_limited(response: httpx.Response, limit: int) -> bytes:
    '''异步读取 HTTP 响应体，并限制响应数据的最大大小，防止解析服务返回过大的文件'''
    response.raise_for_status()
    body = bytearray()
    async for part in response.aiter_bytes(chunk_size=64 * 1024):
        if len(body) + len(part) > limit:
            raise ResponseLimitError("解析服务响应过大")
        body.extend(part)
    return bytes(body)
