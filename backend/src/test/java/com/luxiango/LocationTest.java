package com.luxiango;

import com.luxiango.dto.LocationDTO;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class LocationTest {
    @Test void validateEphemeralDeviceLocations() {
        double now = System.currentTimeMillis()/1000.0;
        assertTrue(new LocationDTO(31.23,121.47,"wgs84",25.,now).valid());
        assertFalse(new LocationDTO(Double.NaN,121.47,"wgs84",25.,now).valid());
        assertFalse(new LocationDTO(31.23,181.,"wgs84",25.,now).valid());
        assertFalse(new LocationDTO(31.23,121.47,"gcj02",25.,now).valid());
        assertFalse(new LocationDTO(31.23,121.47,"wgs84",25.,now-301).valid());
        assertFalse(new LocationDTO(31.23,121.47,"wgs84",25.,now+60).valid());
    }
}
