ALTER TABLE chat_request DROP COLUMN search_count;

-- Preserve messages, routes and confirmation data; remove retired web-search artifacts only.
UPDATE chat_turn SET artifacts=JSON_REMOVE(artifacts,'$.sources')
WHERE JSON_CONTAINS_PATH(artifacts,'one','$.sources');
UPDATE chat_turn SET artifacts=JSON_REMOVE(artifacts,'$.status')
WHERE JSON_UNQUOTE(JSON_EXTRACT(artifacts,'$.status.stage'))='web_search';
