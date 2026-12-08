package com.example.photoviewer;

import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.res.Configuration;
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
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.lifecycle.MutableLiveData;
import androidx.lifecycle.ViewModel;
import androidx.lifecycle.ViewModelProvider;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class ReturnCaptureActivity extends AppCompatActivity {
    static final String EXTRA_CHECKOUT = "checkout";
    private static final String PHOTO_PATH = "photoPath";
    private static final String CAMERA_PATH = "cameraPath";
    private static final String RECEIPT = "receipt";
    private static final String INSPECTION_ID = "inspectionId";
    private static final String MANUAL_QUANTITIES = "manualQuantities";

    private EditText loanNumber;
    private ImageView preview;
    private Button takePhoto;
    private Button pickPhoto;
    private Button upload;
    private Button editQuantities;
    private TextView status;
    private CaptureState state;
    private File previewedPhoto;
    private boolean checkout;

    private final ActivityResultLauncher<Uri> camera = registerForActivityResult(
            new ActivityResultContracts.TakePicture(), this::onPhotoTaken);
    private final ActivityResultLauncher<String> picker = registerForActivityResult(
            new ActivityResultContracts.GetContent(), uri -> {
                if (uri != null) {
                    state.importPhoto(uri, getApplicationContext());
                }
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_return_capture);
        View root = findViewById(R.id.return_capture_screen);
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return insets;
        });
        int nightMode = getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK;
        WindowCompat.getInsetsController(getWindow(), root)
                .setAppearanceLightStatusBars(nightMode != Configuration.UI_MODE_NIGHT_YES);

        loanNumber = findViewById(R.id.return_loan_number);
        preview = findViewById(R.id.return_photo_preview);
        takePhoto = findViewById(R.id.return_take_photo);
        pickPhoto = findViewById(R.id.return_pick_photo);
        upload = findViewById(R.id.return_submit_photo);
        editQuantities = findViewById(R.id.return_edit_capture_quantities);
        status = findViewById(R.id.return_upload_status);
        checkout = getIntent().getBooleanExtra(EXTRA_CHECKOUT, false);
        TextView heading = findViewById(R.id.return_capture_heading);
        heading.setText(checkout ? R.string.checkout_capture_title : R.string.return_capture_title);
        upload.setText(checkout ? R.string.checkout_submit_photo : R.string.return_submit_photo);
        state = new ViewModelProvider(this).get(CaptureState.class);
        if (savedInstanceState != null && state.photo == null && state.cameraOutput == null) {
            state.photo = savedFile(savedInstanceState, PHOTO_PATH);
            state.cameraOutput = savedFile(savedInstanceState, CAMERA_PATH);
            String receipt = savedInstanceState.getString(RECEIPT);
            if (receipt != null) {
                JSONObject quantities;
                try {
                    quantities = new JSONObject(savedInstanceState.getString(MANUAL_QUANTITIES, "{}"));
                } catch (JSONException error) {
                    quantities = new JSONObject();
                }
                state.progress.setValue(new UploadProgress(false, true, receipt,
                        savedInstanceState.getInt(INSPECTION_ID), quantities, ""));
            }
        }
        state.progress.observe(this, progress -> {
            if (previewedPhoto != state.photo) {
                showPreview();
            }
            renderProgress(progress);
        });
        takePhoto.setOnClickListener(view -> launchCamera());
        pickPhoto.setOnClickListener(view -> {
            try {
                picker.launch("image/*");
            } catch (ActivityNotFoundException error) {
                status.setText(R.string.return_photo_pick_error);
            }
        });
        upload.setOnClickListener(view -> confirmUpload());
        editQuantities.setOnClickListener(view -> editUploadedQuantities());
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
            outState.putInt(INSPECTION_ID, current.inspectionId);
            outState.putString(MANUAL_QUANTITIES, current.quantities.toString());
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
    }

    private void showPreview() {
        previewedPhoto = state.photo;
        Bitmap thumbnail = null;
        try {
            if (state.photo != null && state.photo.isFile()) {
                thumbnail = PhotoPreview.decode(state.photo);
            }
        } catch (IOException ignored) {
            // The progress view prompts the user to select or take another photo.
        }
        preview.setImageBitmap(thumbnail);
        preview.setVisibility(thumbnail == null ? View.GONE : View.VISIBLE);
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
                (username, password) -> state.upload(loan, checkout, username, password, getApplicationContext()));
    }

    private void renderProgress(UploadProgress progress) {
        loanNumber.setEnabled(!progress.running && !progress.finished);
        takePhoto.setEnabled(!progress.running);
        pickPhoto.setEnabled(!progress.running);
        upload.setEnabled(!progress.running && !progress.finished && preview.getDrawable() != null);
        editQuantities.setVisibility(progress.inspectionId > 0 ? View.VISIBLE : View.GONE);
        editQuantities.setEnabled(!progress.running);
        if (progress.message.isEmpty() && state.photo != null && preview.getDrawable() == null) {
            status.setText(R.string.return_photo_error);
        } else {
            String text = progress.message;
            String summary = ManualQuantityDialog.summarize(this, progress.quantities);
            if (!summary.isEmpty()) {
                text += "\n" + summary;
            }
            if (!progress.quantityStatus.isEmpty()) {
                text += "\n" + progress.quantityStatus;
            }
            status.setText(text);
        }
    }

    private void editUploadedQuantities() {
        UploadProgress current = state.progress.getValue();
        if (current == null || current.inspectionId <= 0 || current.running) {
            return;
        }
        ManualQuantityDialog.show(this, current.quantities, quantities -> {
            Context context = getApplicationContext();
            if (state.token == null) {
                ReturnLoginDialog.show(this, R.string.return_save_quantities,
                        (username, password) -> state.saveQuantities(quantities, username, password, context));
            } else {
                state.saveQuantities(quantities, null, null, context);
            }
        });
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
        private String token;

        void importPhoto(Uri uri, Context context) {
            UploadProgress previous = progress.getValue();
            progress.setValue(previous.withMessage(true, context.getString(R.string.return_photo_importing)));
            executor.execute(() -> {
                File imported = null;
                try {
                    imported = File.createTempFile("selected-return-", ".img", context.getCacheDir());
                    try (InputStream input = context.getContentResolver().openInputStream(uri);
                         FileOutputStream output = new FileOutputStream(imported)) {
                        if (input == null) {
                            throw new IOException("Cannot open selected photo");
                        }
                        byte[] buffer = new byte[8192];
                        int count;
                        while ((count = input.read(buffer)) != -1) {
                            output.write(buffer, 0, count);
                        }
                    }
                    if (PhotoPreview.supportedMimeType(imported) == null) {
                        progress.postValue(previous.withMessage(false, context.getString(R.string.return_photo_format_error)));
                        return;
                    }
                    deletePhoto(photo);
                    photo = imported;
                    imported = null;
                    progress.postValue(new UploadProgress(false, false, ""));
                } catch (IOException | SecurityException error) {
                    progress.postValue(previous.withMessage(false, context.getString(R.string.return_photo_error)));
                } finally {
                    deletePhoto(imported);
                }
            });
        }

        void upload(int loan, boolean checkout, String username, String password, Context context) {
            File snapshot = photo;
            progress.setValue(new UploadProgress(true, false, context.getString(R.string.return_uploading)));
            executor.execute(() -> {
                try {
                    ReturnInspectionApi api = new ReturnInspectionApi(BuildConfig.PHOTO_BLOG_URL);
                    String session = api.login(username, password);
                    JSONObject created = api.uploadInspection(loan, checkout, snapshot, session);
                    UploadProgress receipt = receipt(created, "", context);
                    token = session;
                    progress.postValue(receipt);
                } catch (ReturnInspectionApi.HttpError error) {
                    String message;
                    switch (error.reason) {
                        case "loan_number_in_use":
                            message = context.getString(R.string.checkout_number_in_use);
                            break;
                        case "loan_not_found":
                            message = context.getString(R.string.return_loan_not_found);
                            break;
                        case "checkout_first":
                            message = context.getString(R.string.return_checkout_first);
                            break;
                        case "loan_closed":
                            message = context.getString(R.string.return_loan_closed);
                            break;
                        default:
                            message = checkout && !error.login && error.code == 404
                                    ? context.getString(R.string.checkout_unavailable)
                                    : context.getString(error.login ? R.string.return_login_failed
                                            : R.string.return_upload_failed, error.code);
                    }
                    progress.postValue(new UploadProgress(false, false, message));
                } catch (IOException | org.json.JSONException error) {
                    progress.postValue(new UploadProgress(false, false, context.getString(R.string.return_connection_failed)));
                }
            });
        }

        void saveQuantities(JSONObject quantities, String username, String password, Context context) {
            UploadProgress current = progress.getValue();
            if (current == null || current.inspectionId <= 0 || current.running) {
                return;
            }
            progress.setValue(current.withQuantityStatus(true, current.inspectionId,
                    context.getString(R.string.return_quantities_saving)));
            executor.execute(() -> {
                try {
                    ReturnInspectionApi api = new ReturnInspectionApi(BuildConfig.PHOTO_BLOG_URL);
                    String session = username == null ? token : api.login(username, password);
                    JSONObject updated = api.saveManualQuantities(current.inspectionId, quantities, session);
                    token = session;
                    progress.postValue(receipt(updated, context.getString(R.string.return_quantities_saved), context));
                } catch (IOException | JSONException error) {
                    int editableId = current.inspectionId;
                    if (error instanceof ReturnInspectionApi.HttpError) {
                        int code = ((ReturnInspectionApi.HttpError) error).code;
                        if (code == 401) {
                            token = null;
                        } else if (code == 409) {
                            editableId = 0;
                        }
                    }
                    progress.postValue(current.withQuantityStatus(false, editableId,
                            ManualQuantityDialog.errorMessage(context, error)));
                }
            });
        }

        private UploadProgress receipt(JSONObject payload, String feedback, Context context) throws JSONException {
            int inspectionId = payload.getInt("id");
            String message = context.getString(R.string.return_uploaded,
                    payload.getInt("loan"), inspectionId, payload.getString("status_display"));
            return new UploadProgress(false, true, message,
                    payload.optBoolean("can_edit_quantities") ? inspectionId : 0,
                    ManualQuantityDialog.fromInspection(payload), feedback);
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
        final int inspectionId;
        final JSONObject quantities;
        final String quantityStatus;

        UploadProgress(boolean running, boolean finished, String message) {
            this(running, finished, message, 0, new JSONObject(), "");
        }

        UploadProgress(boolean running, boolean finished, String message,
                       int inspectionId, JSONObject quantities, String quantityStatus) {
            this.running = running;
            this.finished = finished;
            this.message = message;
            this.inspectionId = inspectionId;
            this.quantities = quantities;
            this.quantityStatus = quantityStatus;
        }

        UploadProgress withMessage(boolean running, String message) {
            return new UploadProgress(running, finished, message, inspectionId, quantities, "");
        }

        UploadProgress withQuantityStatus(boolean running, int inspectionId, String feedback) {
            return new UploadProgress(running, finished, message, inspectionId, quantities, feedback);
        }
    }
}
