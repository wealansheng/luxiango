package com.luxiango.service;
import com.luxiango.dto.FilterDTO;
import com.luxiango.vo.PageVO;
import java.util.*;
public interface OperationsService {
    PageVO<Map<String,Object>> search(String resource,FilterDTO filter);
    Map<String,Object> statistics(FilterDTO filter);
    Map<String,Object> health();
}
