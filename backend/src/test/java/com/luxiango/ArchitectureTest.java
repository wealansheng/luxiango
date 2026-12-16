package com.luxiango;
import org.junit.jupiter.api.Test;
import java.nio.file.*;
import static org.junit.jupiter.api.Assertions.*;
class ArchitectureTest {
    @Test void sqlStaysInMappersAndControllersUseServices() throws Exception {
        Path root=Path.of("src/main/java/com/luxiango");
        try(var files=Files.walk(root)) { for(Path path:files.filter(p->p.toString().endsWith(".java")).toList()) {
            String source=Files.readString(path),relative=root.relativize(path).toString().replace('\\','/');
            if(!relative.startsWith("mapper/")) assertFalse(java.util.regex.Pattern.compile("\\\"(?:SELECT |INSERT INTO |UPDATE |DELETE FROM )",java.util.regex.Pattern.CASE_INSENSITIVE).matcher(source).find(),relative+" contains SQL outside mapper");
            if(relative.startsWith("controller/")) assertFalse(source.contains("com.luxiango.mapper"),relative+" must not depend on mapper");
        } }
    }
    @Test void positionalBindingDoesNotSubstituteQuestionMarksInsideSqlLiterals() {
        String result=com.luxiango.mapper.SqlMapper.Statements.bind(java.util.Map.of("sql","SELECT '?' AS label WHERE id=? AND value='it''s ?'","args",new Object[]{"id"}));
        assertEquals("SELECT '?' AS label WHERE id=#{args[0]} AND value='it''s ?'",result);
    }
}
