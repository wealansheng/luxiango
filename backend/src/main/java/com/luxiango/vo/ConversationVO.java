package com.luxiango.vo;
import java.util.*;
public record ConversationVO(Map<String,Object> conversation,List<Map<String,Object>> turns,Map<String,Object> pending_input) {}
