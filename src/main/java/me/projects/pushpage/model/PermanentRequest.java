package me.projects.pushpage.model;

/** Body of {@code PATCH /pages/{id}}: true pins the page, false makes it expire again. */
public record PermanentRequest(Boolean permanent) {}
