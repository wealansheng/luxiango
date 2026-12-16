package com.luxiango.service;
import jakarta.servlet.http.*;
import java.io.IOException;
public interface ChatService { void chat(HttpServletRequest request,HttpServletResponse response) throws IOException; }
