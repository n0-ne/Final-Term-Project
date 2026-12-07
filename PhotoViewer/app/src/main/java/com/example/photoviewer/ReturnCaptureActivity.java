package com.example.photoviewer;

import android.content.ActivityNotFoundException;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.lifecycle.MutableLiveData;
import androidx.lifecycle.ViewModel;
import androidx.lifecycle.ViewModelProvider;

import java.io.File;
import java.io.IOException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class ReturnCaptureActivity extends AppCompatActivity {
    private static final String PHOTO_PATH = "photoPath";
    private static final String CAMERA_PATH = "cameraPath";
    private static final String RECEIPT = "receipt";

    private EditText loanNumber;
    private ImageView preview;
    private Button takePhoto;
    private Button upload;
    private TextView status;
    private CaptureState state;

    private final ActivityResultLauncher<Uri> camera = registerForActivityResult(
            new ActivityResultContracts.TakePicture(), this::onPhotoTaken);

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_return_capture);
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.return_capture_screen), (view, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return insets;
        });

        loanNumber = findViewById(R.id.return_loan_number);
        preview = findViewById(R.id.return_photo_preview);
        takePhoto = findViewById(R.id.return_take_photo);
        upload = findViewById(R.id.return_submit_photo);
        status = findViewById(R.id.return_upload_status);
        state = new ViewModelProvider(this).get(CaptureState.class);
        if (savedInstanceState != null && state.photo == null && state.cameraOutput == null) {
            state.photo = savedFile(savedInstanceState, PHOTO_PATH);
            state.cameraOutput = savedFile(savedInstanceState, CAMERA_PATH);
            String receipt = savedInstanceState.getString(RECEIPT);
            if (receipt != null) {
                state.progress.setValue(new UploadProgress(false, true, receipt));
            }
        }
        state.progress.observe(this, this::renderProgress);
        showPreview();
        takePhoto.setOnClickListener(view -> launchCamera());
        upload.setOnClickListener(view -> confirmUpload());
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (state.photo != null) {
            outState.putString(PHOTO_PATH, state.photo.getPath());
        }
        if (state.cameraOutput != null) {
            outState.putString(CAMERA_PATH, state.cameraOutput.getPath());
        }
        UploadProgress current = state.progress.getValue();
        if (current != null && current.finished) {
            outState.putString(RECEIPT, current.message);
        }
    }

    private static File savedFile(Bundle state, String key) {
        String path = state.getString(key);
        return path == null ? null : new File(path);
    }

    private void launchCamera() {
        try {
            File folder = new File(getCacheDir(), "return-photos");
            if (!folder.isDirectory() && !folder.mkdirs()) {
                throw new IOException("Cannot create photo directory");
            }
            state.cameraOutput = File.createTempFile("return-", ".jpg", folder);
            Uri output = FileProvider.getUriForFile(this, getPackageName() + ".returnphotos", state.cameraOutput);
            camera.launch(output);
        } catch (ActivityNotFoundException | IOException error) {
            deletePhoto(state.cameraOutput);
            state.cameraOutput = null;
            status.setText(R.string.return_camera_error);
        }
    }

    private void onPhotoTaken(boolean saved) {
        File captured = state.cameraOutput;
        state.cameraOutput = null;
        if (!saved || captured == null || captured.length() == 0) {
            deletePhoto(captured);
            if (saved) {
                status.setText(R.string.return_photo_error);
            }
            return;
        }
        deletePhoto(state.photo);
        state.photo = captured;
        state.progress.setValue(new UploadProgress(false, false, ""));
        showPreview();
    }

    private void showPreview() {
        Bitmap thumbnail = null;
        try {
            if (state.photo != null && state.photo.isFile()) {
                thumbnail = PhotoPreview.decode(state.photo);
            }
        } catch (IOException ignored) {
            // The user can retake the photo if it cannot be decoded.
        }
        preview.setImageBitmap(thumbnail);
        preview.setVisibility(thumbnail == null ? View.GONE : View.VISIBLE);
        UploadProgress progress = state.progress.getValue();
        if (progress != null) {
            renderProgress(progress);
        }
        if (thumbnail == null && state.photo != null) {
            status.setText(R.string.return_photo_error);
        }
    }

    private void confirmUpload() {
        int loan;
        try {
            loan = Integer.parseInt(loanNumber.getText().toString().trim());
            if (loan <= 0) {
                throw new NumberFormatException();
            }
        } catch (NumberFormatException error) {
            loanNumber.setError(getString(R.string.return_loan_number_error));
            loanNumber.requestFocus();
            return;
        }

        ReturnLoginDialog.show(this, R.string.return_submit_photo,
                (username, password) -> state.upload(loan, username, password, getApplicationContext()));
    }

    private void renderProgress(UploadProgress progress) {
        loanNumber.setEnabled(!progress.running && !progress.finished);
        takePhoto.setEnabled(!progress.running);
        upload.setEnabled(!progress.running && !progress.finished && preview.getDrawable() != null);
        status.setText(progress.message);
    }

    private static void deletePhoto(File photo) {
        if (photo != null) {
            photo.delete();
        }
    }

    public static class CaptureState extends ViewModel {
        private final ExecutorService executor = Executors.newSingleThreadExecutor();
        private final MutableLiveData<UploadProgress> progress = new MutableLiveData<>(new UploadProgress(false, false, ""));
        private File photo;
        private File cameraOutput;

        void upload(int loan, String username, String password, android.content.Context context) {
            File snapshot = photo;
            progress.setValue(new UploadProgress(true, false, context.getString(R.string.return_uploading)));
            executor.execute(() -> {
                try {
                    ReturnInspectionApi api = new ReturnInspectionApi(BuildConfig.PHOTO_BLOG_URL);
                    String token = api.login(username, password);
                    var created = api.uploadReturn(loan, snapshot, token);
                    String receipt = context.getString(R.string.return_uploaded,
                            created.getInt("loan"), created.getInt("id"), created.getString("status_display"));
                    progress.postValue(new UploadProgress(false, true, receipt));
                } catch (ReturnInspectionApi.HttpError error) {
                    int message = error.login ? R.string.return_login_failed : R.string.return_upload_failed;
                    progress.postValue(new UploadProgress(false, false, context.getString(message, error.code)));
                } catch (IOException | org.json.JSONException error) {
                    progress.postValue(new UploadProgress(false, false, context.getString(R.string.return_connection_failed)));
                }
            });
        }

        @Override
        protected void onCleared() {
            executor.execute(() -> {
                deletePhoto(photo);
                deletePhoto(cameraOutput);
            });
            executor.shutdown();
        }
    }

    private static final class UploadProgress {
        final boolean running;
        final boolean finished;
        final String message;

        UploadProgress(boolean running, boolean finished, String message) {
            this.running = running;
            this.finished = finished;
            this.message = message;
        }
    }
}
