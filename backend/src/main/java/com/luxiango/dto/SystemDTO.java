package com.luxiango.dto;

import java.util.*;

/** Shared command fields for the small system-management forms; resource-specific validation is in SystemService. */
public record SystemDTO(String id,String username,String display_name,String password,Boolean enabled,List<String> role_ids,
                        String name,String code,List<String> permission_ids,String kind,String component,String parent_id,Integer sort_order,String label,String value,String icon) {
    public Map<String,Object> values() {
        var result=new LinkedHashMap<String,Object>();
        String[] keys={"id","username","display_name","password","enabled","role_ids","name","code","permission_ids","kind","component","parent_id","sort_order","label","value","icon"};
        Object[] values={id,username,display_name,password,enabled,role_ids,name,code,permission_ids,kind,component,parent_id,sort_order,label,value,icon};
        for(int i=0;i<keys.length;i++) if(values[i]!=null) result.put(keys[i],values[i]);
        return result;
    }
}
