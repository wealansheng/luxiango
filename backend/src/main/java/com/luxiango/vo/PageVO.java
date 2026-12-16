package com.luxiango.vo;
import java.util.*;
public record PageVO<T>(List<T> items,long total,int page,int size) {}
