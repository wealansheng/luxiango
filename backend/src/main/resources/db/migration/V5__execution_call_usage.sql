ALTER TABLE chat_request
    ADD COLUMN model_calls BIGINT NULL,
    ADD COLUMN tool_calls BIGINT NULL,
    ADD COLUMN tool_counts JSON NULL,
    ADD COLUMN tencent_api_calls BIGINT NULL,
    ADD COLUMN tencent_api_counts JSON NULL;
