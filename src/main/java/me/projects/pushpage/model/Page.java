package me.projects.pushpage.model;

import com.fasterxml.jackson.annotation.JsonFormat;
import com.fasterxml.jackson.annotation.JsonProperty;

import java.time.Instant;

public record Page(
        String id,
        String title,
        @JsonProperty("created_at") @JsonFormat(shape = JsonFormat.Shape.STRING) Instant createdAt,
        @JsonProperty("deleted_at") @JsonFormat(shape = JsonFormat.Shape.STRING) Instant deletedAt,
        @JsonProperty("expires_at") @JsonFormat(shape = JsonFormat.Shape.STRING) Instant expiresAt,
        String url,
        @JsonProperty("user_id") String userId,
        boolean permanent
) {
    /** Non-permanent page. */
    public Page(String id, String title, Instant createdAt, Instant deletedAt, Instant expiresAt, String url, String userId) {
        this(id, title, createdAt, deletedAt, expiresAt, url, userId, false);
    }
}
