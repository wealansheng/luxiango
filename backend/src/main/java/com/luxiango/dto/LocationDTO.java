package com.luxiango.dto;

/** Ephemeral, request-scoped device coordinates. Never written into conversation history. */
public record LocationDTO(Double latitude, Double longitude, String coordinate_system,
                          Double accuracy_meters, Double captured_at) {
    public boolean valid() {
        if (latitude == null || longitude == null || accuracy_meters == null || captured_at == null
                || !Double.isFinite(latitude) || !Double.isFinite(longitude)
                || !Double.isFinite(accuracy_meters) || !Double.isFinite(captured_at)) return false;
        double age = System.currentTimeMillis() / 1000.0 - captured_at;
        return Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180 && "wgs84".equals(coordinate_system)
                && accuracy_meters >= 0 && accuracy_meters <= 100000 && age >= -30 && age <= 300;
    }
}
