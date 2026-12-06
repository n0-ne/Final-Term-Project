package com.example.photoviewer;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

final class ReturnInspectionApi {
    private final String serverUrl;

    ReturnInspectionApi(String serverUrl) {
        this.serverUrl = serverUrl;
    }

    String login(String username, String password) throws IOException, JSONException {
        byte[] body = new JSONObject().put("username", username).put("password", password)
                .toString().getBytes(StandardCharsets.UTF_8);
        HttpURLConnection connection = openPost("/api-token-auth/", "application/json");
        try {
            connection.setFixedLengthStreamingMode(body.length);
            try (OutputStream output = connection.getOutputStream()) {
                output.write(body);
            }
            return readResponse(connection, HttpURLConnection.HTTP_OK, true).getString("token");
        } finally {
            connection.disconnect();
        }
    }

    JSONObject uploadReturn(int loanNumber, File photo, String token) throws IOException, JSONException {
        String boundary = UUID.randomUUID().toString();
        byte[] header = ("--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"loan\"\r\n\r\n" + loanNumber + "\r\n"
                + "--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"photo\"; filename=\"return-" + loanNumber + ".jpg\"\r\n"
                + "Content-Type: image/jpeg\r\n\r\n").getBytes(StandardCharsets.UTF_8);
        byte[] footer = ("\r\n--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8);
        HttpURLConnection connection = openPost("/api_root/return-inspections/",
                "multipart/form-data; boundary=" + boundary);
        try {
            connection.setRequestProperty("Authorization", "Token " + token);
            connection.setFixedLengthStreamingMode(header.length + photo.length() + footer.length);
            try (InputStream input = new FileInputStream(photo); OutputStream output = connection.getOutputStream()) {
                output.write(header);
                copy(input, output);
                output.write(footer);
            }
            return readResponse(connection, HttpURLConnection.HTTP_CREATED, false);
        } finally {
            connection.disconnect();
        }
    }

    private HttpURLConnection openPost(String path, String contentType) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(serverUrl + path).openConnection();
        connection.setRequestMethod("POST");
        connection.setDoOutput(true);
        connection.setConnectTimeout(10_000);
        connection.setReadTimeout(30_000);
        connection.setInstanceFollowRedirects(false);
        connection.setRequestProperty("Content-Type", contentType);
        connection.setRequestProperty("Accept", "application/json");
        return connection;
    }

    private JSONObject readResponse(HttpURLConnection connection, int expectedStatus, boolean login)
            throws IOException, JSONException {
        int code = connection.getResponseCode();
        if (code != expectedStatus) {
            throw new HttpError(code, login);
        }
        try (InputStream input = connection.getInputStream(); ByteArrayOutputStream body = new ByteArrayOutputStream()) {
            copy(input, body);
            return new JSONObject(body.toString(StandardCharsets.UTF_8.name()));
        }
    }

    private static void copy(InputStream input, OutputStream output) throws IOException {
        byte[] buffer = new byte[8192];
        int size;
        while ((size = input.read(buffer)) != -1) {
            output.write(buffer, 0, size);
        }
    }

    static final class HttpError extends IOException {
        final int code;
        final boolean login;

        HttpError(int code, boolean login) {
            this.code = code;
            this.login = login;
        }
    }
}
