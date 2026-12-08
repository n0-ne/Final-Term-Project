package com.example.photoviewer;

import android.util.Log;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

final class ReturnInspectionApi {
    private static final String TAG = "ReturnInspectionApi";
    private static final String INSPECTIONS = "/api_root/return-inspections/";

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
            return new JSONObject(readResponse(connection, HttpURLConnection.HTTP_OK, true)).getString("token");
        } finally {
            connection.disconnect();
        }
    }

    JSONObject uploadInspection(int loanNumber, boolean checkout, File photo, String token)
            throws IOException, JSONException {
        String mimeType = PhotoPreview.supportedMimeType(photo);
        if (mimeType == null) {
            throw new IOException("Unsupported return photo");
        }
        String extension = mimeType.equals("image/jpeg") ? "jpg" : mimeType.substring("image/".length());
        String boundary = UUID.randomUUID().toString();
        byte[] header = ("--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"loan\"\r\n\r\n" + loanNumber + "\r\n"
                + "--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"photo\"; filename=\"return-" + loanNumber + "." + extension + "\"\r\n"
                + "Content-Type: " + mimeType + "\r\n\r\n").getBytes(StandardCharsets.UTF_8);
        byte[] footer = ("\r\n--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8);
        HttpURLConnection connection = openPost(checkout ? INSPECTIONS + "checkout/" : INSPECTIONS,
                "multipart/form-data; boundary=" + boundary);
        try {
            connection.setRequestProperty("Authorization", "Token " + token);
            connection.setFixedLengthStreamingMode(header.length + photo.length() + footer.length);
            try (InputStream input = new FileInputStream(photo); OutputStream output = connection.getOutputStream()) {
                output.write(header);
                copy(input, output);
                output.write(footer);
            }
            return new JSONObject(readResponse(connection, HttpURLConnection.HTTP_CREATED, false));
        } finally {
            connection.disconnect();
        }
    }

    JSONArray listInspections(String token) throws IOException, JSONException {
        return new JSONArray(getJson(INSPECTIONS, token));
    }

    JSONObject getInspection(int inspectionId, String token) throws IOException, JSONException {
        return new JSONObject(getJson(INSPECTIONS + inspectionId + "/", token));
    }

    JSONObject saveManualQuantities(int inspectionId, JSONObject quantities, String token)
            throws IOException, JSONException {
        byte[] body = new JSONObject().put("quantities", quantities).toString().getBytes(StandardCharsets.UTF_8);
        HttpURLConnection connection = openPost(INSPECTIONS + inspectionId + "/manual-quantities/", "application/json");
        try {
            connection.setRequestProperty("Authorization", "Token " + token);
            connection.setFixedLengthStreamingMode(body.length);
            try (OutputStream output = connection.getOutputStream()) {
                output.write(body);
            }
            return new JSONObject(readResponse(connection, HttpURLConnection.HTTP_OK, false));
        } finally {
            connection.disconnect();
        }
    }

    void downloadImage(int inspectionId, String resultImage, String token, File output) throws IOException {
        URL base = new URL(serverUrl);
        URL url = resultImage.isEmpty()
                ? new URL(base, INSPECTIONS + inspectionId + "/original/") : new URL(base, resultImage);
        if (!base.getProtocol().equals(url.getProtocol()) || !base.getHost().equalsIgnoreCase(url.getHost())
                || effectivePort(base) != effectivePort(url) || url.getUserInfo() != null) {
            throw new IOException("Invalid return inspection image URL");
        }

        HttpURLConnection connection = open(url, "GET", "*/*");
        try {
            if (resultImage.isEmpty()) {
                connection.setRequestProperty("Authorization", "Token " + token);
            }
            requireStatus(connection, HttpURLConnection.HTTP_OK, false);
            try (InputStream input = connection.getInputStream(); OutputStream destination = new FileOutputStream(output)) {
                copy(input, destination);
            }
        } finally {
            connection.disconnect();
        }
    }

    private static int effectivePort(URL url) {
        return url.getPort() == -1 ? url.getDefaultPort() : url.getPort();
    }

    private String getJson(String path, String token) throws IOException {
        HttpURLConnection connection = open(new URL(serverUrl + path), "GET", "application/json");
        try {
            connection.setRequestProperty("Authorization", "Token " + token);
            return readResponse(connection, HttpURLConnection.HTTP_OK, false);
        } finally {
            connection.disconnect();
        }
    }

    private HttpURLConnection openPost(String path, String contentType) throws IOException {
        HttpURLConnection connection = open(new URL(serverUrl + path), "POST", "application/json");
        connection.setDoOutput(true);
        connection.setRequestProperty("Content-Type", contentType);
        return connection;
    }

    private static HttpURLConnection open(URL url, String method, String accept) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) url.openConnection();
        connection.setRequestMethod(method);
        connection.setConnectTimeout(10_000);
        connection.setReadTimeout(30_000);
        connection.setInstanceFollowRedirects(false);
        connection.setUseCaches(false);
        connection.setRequestProperty("Accept", accept);
        return connection;
    }

    private static void requireStatus(HttpURLConnection connection, int expectedStatus, boolean login)
            throws IOException {
        int code = connection.getResponseCode();
        Log.i(TAG, connection.getRequestMethod() + " " + connection.getURL().getPath() + " -> HTTP " + code);
        if (code != expectedStatus) {
            String reason = code == HttpURLConnection.HTTP_BAD_REQUEST
                    && expectedStatus == HttpURLConnection.HTTP_CREATED ? uploadErrorReason(connection) : "";
            throw new HttpError(code, login, reason);
        }
    }

    private static String uploadErrorReason(HttpURLConnection connection) {
        try (InputStream input = connection.getErrorStream()) {
            if (input != null) {
                JSONArray codes = new JSONObject(readBody(input)).optJSONArray("code");
                return codes == null ? "" : codes.optString(0);
            }
        } catch (IOException | JSONException ignored) {
            // The HTTP status still identifies the failed request.
        }
        return "";
    }

    private static String readResponse(HttpURLConnection connection, int expectedStatus, boolean login)
            throws IOException {
        requireStatus(connection, expectedStatus, login);
        try (InputStream input = connection.getInputStream()) {
            return readBody(input);
        }
    }

    private static String readBody(InputStream input) throws IOException {
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        copy(input, body);
        return body.toString(StandardCharsets.UTF_8.name());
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
        final String reason;

        HttpError(int code, boolean login, String reason) {
            this.code = code;
            this.login = login;
            this.reason = reason;
        }
    }
}
