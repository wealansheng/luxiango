package com.luxiango.chat;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;
import static org.junit.jupiter.api.Assertions.*;

/** 纯契约测试，不启动 Spring 容器或监听端口。 */
class HumanInputContractsTest {
    final ObjectMapper json = new ObjectMapper();

    @Test void supportsSeparateBoundedOtherInputs() throws Exception {
        assertTrue(HumanInputContracts.validSubmission(json.readTree("""
                {"action":"submit","values":{"place":""},"custom_values":{"place":"其他地址"}}
                """)));
        for (String custom : new String[]{"[]","{\"place\":12}","{\"constructor\":\"x\"}","{\"place\":\""+"x".repeat(161)+"\"}"}) {
            assertFalse(HumanInputContracts.validSubmission(json.readTree("{\"action\":\"submit\",\"values\":{},\"custom_values\":"+custom+"}")));
        }
    }

    @Test void acceptsAgentDefinedFieldsWithoutBusinessWhitelist() throws Exception {
        var data = json.readTree("""
                {"question":"确认预算和兴趣","resume_token":"%s","fields":["budget_1","pace","interests","trip_days","meeting_place"]}
                """.formatted("a".repeat(43)));
        assertTrue(HumanInputContracts.validRequest(data));
        assertTrue(HumanInputContracts.validSubmission(json.readTree("""
                {"action":"submit","values":{"budget_1":"200","pace":"relaxed","interests":["food","history"]}}
                """)));
    }

    @Test void rejectsReservedDuplicateAndMalformedKeys() throws Exception {
        for (String field : new String[]{"constructor", "prototype", "__proto__", "bad-key", "123"}) {
            assertFalse(HumanInputContracts.fieldKey(field));
        }
        var duplicate = json.readTree("""
                {"question":"确认","resume_token":"%s","fields":["budget","budget"]}
                """.formatted("a".repeat(43)));
        assertFalse(HumanInputContracts.validRequest(duplicate));
    }

    @Test void sanitizesCustomCardWithoutChangingTypedDefaults() throws Exception {
        var card = json.readTree("""
                {"title":"游玩安排","submit_label":"确认","cancel_label":"取消","private":"hidden","fields":[
                  {"key":"budget_1","type":"text","label":"预算","required":true,"max_length":100,"default":"200"},
                  {"key":"interests","type":"multi_select","label":"兴趣","required":false,"default":["food"],
                   "options":[{"value":"food","label":"美食","private":"hidden"}]}]}
                """);
        String publicJson = json.writeValueAsString(HumanInputContracts.publicCard(card));
        assertTrue(publicJson.contains("budget_1"));
        assertTrue(publicJson.contains("multi_select"));
        assertFalse(publicJson.contains("private"));
        assertFalse(publicJson.contains("hidden"));
    }
}
