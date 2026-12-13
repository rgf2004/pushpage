package me.projects.pushpage.model;

import com.fasterxml.jackson.annotation.JsonFormat;
import com.fasterxml.jackson.annotation.JsonProperty;
import java.time.Instant;

/** {@code expires_at} is null when the page is permanent. */
public record PublishResponse(
        String url,
        String id,
        @JsonProperty("expires_at") @JsonFormat(shape = JsonFormat.Shape.STRING) Instant expiresAt,
        boolean permanent
) {
    public PublishResponse(String url, String id, Instant expiresAt) {
        this(url, id, expiresAt, false);
    }
}
