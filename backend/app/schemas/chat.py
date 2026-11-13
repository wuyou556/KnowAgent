from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=255)
    # 长文档上传走单独流程；这里限制普通聊天输入。
    message: str = Field(min_length=1, max_length=8000)

    @field_validator("session_id", "message")
    @classmethod
    def reject_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("不能为空白字符串")
        return value

