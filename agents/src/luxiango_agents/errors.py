class ChatError(Exception):
    # 仅承载可公开的业务错误码和说明；原始上游异常通过异常链保留，不发送给客户端。
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
