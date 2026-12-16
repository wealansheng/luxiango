package com.luxiango.service;
import com.luxiango.dto.SystemDTO;
import com.luxiango.vo.*;
import java.util.Map;
public interface SystemService {
    static String permission(String resource,boolean write) { String prefix=switch(resource) { case "admins"->"sys:admin";case "roles"->"sys:role";case "permissions"->"sys:permission";case "users"->"app:user";case "dictionaries","items"->"sys:dict";default->throw com.luxiango.common.ApiException.missing(); };return prefix+(write?":write":":read"); }
    PageVO<Map<String,Object>> list(String resource,String q,int page,int size,String dictionary);
    IdVO save(String resource,String id,SystemDTO dto,String dictionary);
    SuccessVO delete(String resource,String id,String dictionary);
    SuccessVO reset(String resource,String id,String password);
}
