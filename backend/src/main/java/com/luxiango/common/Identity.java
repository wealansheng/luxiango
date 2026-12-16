package com.luxiango.common;


public record Identity(String id, String realm, String name, boolean mustChangePassword, int version, String sessionKey) {}
