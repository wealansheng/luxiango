package com.luxiango.service;

import com.luxiango.common.Identity;
import java.util.Map;

public interface Accounts {
    String register(String username,String password);
    String authenticate(String realm,String username,String password);
    String wechat(String openId);
    void changePassword(Identity identity,String oldPassword,String newPassword);
    String bind(Identity identity,String username,String password);
    Map<String,Object> profile(Identity identity);
}
