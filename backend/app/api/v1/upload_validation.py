"""上传接口的输入校验边界。"""

from fastapi.responses import JSONResponse


def validate_upload(service, filename: str, content: bytes):
    try:
        service._validate_filename(filename)
        service._validate_size(content)
        service._validate_encoding(content)
    except UnicodeDecodeError:
        message = "文件编码错误，请使用 UTF-8 编码"
    except ValueError as exc:
        message = str(exc)
    else:
        return None
    return JSONResponse(status_code=400, content={
        "success": False, "error_code": "VALIDATION_ERROR", "message": message,
    })
