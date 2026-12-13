package me.projects.pushpage.model;

/** {@code permanent}: null/false = normal expiring page, true = keep until unpinned or deleted (signed-in users only). */
public record PublishRequest(String html, String title, Boolean permanent) {
    public PublishRequest(String html, String title) {
        this(html, title, null);
    }
}
