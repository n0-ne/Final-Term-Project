package com.example.photoviewer;

import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.ListView;
import android.widget.SearchView;
import android.widget.TextView;

import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.lifecycle.MutableLiveData;
import androidx.lifecycle.ViewModel;
import androidx.lifecycle.ViewModelProvider;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class ReturnResultsActivity extends AppCompatActivity {
    private ResultsState state;
    private TextView heading;
    private Button action;
    private TextView message;
    private SearchView search;
    private ListView list;
    private View detail;
    private TextView metadata;
    private TextView quantities;
    private TextView laptopCandidates;
    private TextView manualQuantities;
    private Button editQuantities;
    private ImageView image;
    private Button chooseDetection;
    private Button showOverview;
    private TextView focusMessage;
    private DetectionFocusView focusImage;
    private ArrayAdapter<InspectionRow> adapter;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_return_results);
        View root = findViewById(R.id.return_results_screen);
        int sidePadding = root.getPaddingLeft();
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            view.setPadding(sidePadding + bars.left, bars.top, sidePadding + bars.right, bars.bottom);
            return insets;
        });
        int nightMode = getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK;
        WindowCompat.getInsetsController(getWindow(), root)
                .setAppearanceLightStatusBars(nightMode != Configuration.UI_MODE_NIGHT_YES);

        heading = findViewById(R.id.return_results_heading);
        action = findViewById(R.id.return_results_action);
        message = findViewById(R.id.return_results_message);
        search = findViewById(R.id.return_results_search);
        list = findViewById(R.id.return_results_list);
        detail = findViewById(R.id.return_results_detail);
        metadata = findViewById(R.id.return_result_metadata);
        quantities = findViewById(R.id.return_result_counts);
        laptopCandidates = findViewById(R.id.return_result_laptop_candidates);
        manualQuantities = findViewById(R.id.return_result_manual_quantities);
        editQuantities = findViewById(R.id.return_edit_result_quantities);
        image = findViewById(R.id.return_result_photo);
        chooseDetection = findViewById(R.id.return_detection_choose);
        showOverview = findViewById(R.id.return_detection_overview);
        focusMessage = findViewById(R.id.return_detection_message);
        focusImage = findViewById(R.id.return_detection_photo);
        adapter = new ArrayAdapter<>(this, android.R.layout.simple_list_item_1);
        list.setAdapter(adapter);

        state = new ViewModelProvider(this).get(ResultsState.class);
        search.setQuery(state.query, false);
        search.setOnQueryTextListener(new SearchView.OnQueryTextListener() {
            @Override
            public boolean onQueryTextSubmit(String query) {
                search.clearFocus();
                return true;
            }

            @Override
            public boolean onQueryTextChange(String query) {
                state.query = query.trim();
                renderRows(state.current());
                return true;
            }
        });
        state.screen.observe(this, this::render);
        state.focus.observe(this, this::renderFocus);
        chooseDetection.setOnClickListener(view -> {
            InspectionDetail result = state.current().detail;
            if (result == null || result.detections.isEmpty()) {
                return;
            }
            CharSequence[] labels = new CharSequence[result.detections.size()];
            for (int index = 0; index < labels.length; index++) {
                labels[index] = result.detections.get(index).label;
            }
            new AlertDialog.Builder(this).setTitle(R.string.return_detection_choose)
                    .setItems(labels, (dialog, index) ->
                            state.selectDetection(result.detections.get(index), getApplicationContext()))
                    .show();
        });
        showOverview.setOnClickListener(view -> state.focus.setValue(null));
        editQuantities.setOnClickListener(view -> {
            Screen current = state.current();
            if (current != null && !current.loading && current.detail != null && current.detail.canEditQuantities) {
                ManualQuantityDialog.show(this, current.detail.manualQuantities,
                        values -> state.saveQuantities(values, getApplicationContext()));
            }
        });
        list.setOnItemClickListener((parent, view, position, id) -> {
            InspectionRow row = adapter.getItem(position);
            if (row != null) {
                search.clearFocus();
                state.loadDetail(row.id, getApplicationContext());
            }
        });
        action.setOnClickListener(view -> {
            if (state.current().inspectionId != 0) {
                state.showList(getApplicationContext());
            } else {
                refreshList();
            }
        });
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (state.current().inspectionId != 0) {
                    state.showList(getApplicationContext());
                } else {
                    finish();
                }
            }
        });
        if (state.screen.getValue() == null) {
            state.showList(getApplicationContext());
            if (savedInstanceState == null) {
                refreshList();
            }
        }
    }

    private void refreshList() {
        Context context = getApplicationContext();
        if (state.isSignedIn()) {
            state.loadList(null, null, context);
        } else {
            ReturnLoginDialog.show(this, R.string.return_results_login,
                    (username, password) -> state.loadList(username, password, context));
        }
    }

    private void render(Screen screen) {
        boolean showDetail = screen.inspectionId != 0;
        heading.setText(showDetail
                ? (screen.detail != null && screen.detail.row.checkout
                    ? R.string.checkout_result_title : R.string.return_result_title)
                : R.string.return_results_title);
        action.setText(showDetail ? R.string.return_results_back
                : state.isSignedIn() ? R.string.return_results_reload : R.string.return_results_login);
        action.setEnabled(showDetail || !screen.loading);
        boolean showList = !showDetail && state.isSignedIn();
        search.setVisibility(showList ? View.VISIBLE : View.GONE);
        list.setVisibility(showList ? View.VISIBLE : View.GONE);
        list.setEnabled(!screen.loading);
        detail.setVisibility(showDetail && screen.detail != null ? View.VISIBLE : View.GONE);

        renderRows(screen);
        InspectionDetail result = screen.detail;
        if (result == null) {
            image.setImageDrawable(null);
            renderFocus(null);
            return;
        }
        metadata.setText(result.row.label);
        quantities.setVisibility(result.hasResult ? View.VISIBLE : View.GONE);
        quantities.setText(result.quantities);
        laptopCandidates.setText(getString(R.string.return_laptop_candidates, result.laptopCandidateCount));
        laptopCandidates.setVisibility(result.laptopCandidateCount > 0 ? View.VISIBLE : View.GONE);
        String summary = ManualQuantityDialog.summarize(this, result.manualQuantities);
        manualQuantities.setText(summary);
        manualQuantities.setVisibility(summary.isEmpty() ? View.GONE : View.VISIBLE);
        editQuantities.setVisibility(result.canEditQuantities ? View.VISIBLE : View.GONE);
        editQuantities.setEnabled(!screen.loading);
        image.setContentDescription(getString(result.hasResult ? R.string.return_result_image : R.string.return_original_image));
        image.setImageBitmap(result.image);
        renderFocus(state.focus.getValue());
    }

    private void renderFocus(DetectionFocus focus) {
        Screen current = state.current();
        InspectionDetail result = current == null ? null : current.detail;
        boolean selected = focus != null && focus.original != null;
        chooseDetection.setVisibility(result != null && !result.detections.isEmpty() ? View.VISIBLE : View.GONE);
        chooseDetection.setEnabled(focus == null || !focus.loading);
        showOverview.setVisibility(selected ? View.VISIBLE : View.GONE);
        image.setVisibility(selected ? View.GONE : View.VISIBLE);
        focusImage.setVisibility(selected ? View.VISIBLE : View.GONE);
        String status = focus == null ? "" : focus.message;
        if (selected) {
            Detection box = focus.detection;
            focusImage.show(focus.original, box.left, box.top, box.right, box.bottom);
            focusImage.setContentDescription(focus.message);
        } else {
            focusImage.show(null, 0, 0, 0, 0);
        }
        if (focus == null && result != null && result.hasResult && result.detections.isEmpty()) {
            status = getString(R.string.return_detection_empty);
        }
        focusMessage.setText(status);
        focusMessage.setVisibility(status.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private void renderRows(Screen screen) {
        if (screen == null) {
            return;
        }
        String status = screen.message;
        if (screen.inspectionId == 0) {
            List<InspectionRow> matches = new ArrayList<>();
            for (InspectionRow row : screen.rows) {
                if (row.matches(state.query)) {
                    matches.add(row);
                }
            }
            adapter.setNotifyOnChange(false);
            adapter.clear();
            adapter.addAll(matches);
            adapter.notifyDataSetChanged();
            if (status.isEmpty() && !screen.rows.isEmpty() && matches.isEmpty()) {
                status = getString(R.string.return_results_no_matches);
            }
        }
        message.setText(status);
        message.setVisibility(status.isEmpty() ? View.GONE : View.VISIBLE);
    }

    public static class ResultsState extends ViewModel {
        private final ReturnInspectionApi api = new ReturnInspectionApi(BuildConfig.PHOTO_BLOG_URL);
        private final ExecutorService network = Executors.newSingleThreadExecutor();
        private final Handler main = new Handler(Looper.getMainLooper());
        private final MutableLiveData<Screen> screen = new MutableLiveData<>();
        private final MutableLiveData<DetectionFocus> focus = new MutableLiveData<>();
        private Bitmap originalPhoto;
        private String token;
        private String query = "";
        private List<InspectionRow> rows = Collections.emptyList();
        private int generation;

        Screen current() {
            return screen.getValue();
        }

        boolean isSignedIn() {
            return token != null;
        }

        void showList(Context context) {
            generation++;
            clearFocus();
            String message = "";
            if (token == null) {
                message = context.getString(R.string.return_results_account_needed);
            } else if (rows.isEmpty()) {
                message = context.getString(R.string.return_results_empty);
            }
            screen.setValue(new Screen(rows, 0, false, message, null));
        }

        void loadList(String username, String password, Context context) {
            int request = ++generation;
            String existingToken = token;
            showLoading(0, context);
            network.execute(() -> {
                try {
                    String session = username == null ? existingToken : api.login(username, password);
                    JSONArray payload = api.listInspections(session);
                    List<InspectionRow> loaded = new ArrayList<>();
                    for (int index = 0; index < payload.length(); index++) {
                        loaded.add(new InspectionRow(payload.getJSONObject(index), context));
                    }
                    main.post(() -> {
                        if (request == generation) {
                            token = session;
                            rows = loaded;
                            showList(context);
                        }
                    });
                } catch (IOException | JSONException error) {
                    showFailure(request, 0, error, context);
                }
            });
        }

        void loadDetail(int inspectionId, Context context) {
            loadDetail(inspectionId, context, "");
        }

        private void loadDetail(int inspectionId, Context context, String feedback) {
            int request = ++generation;
            String session = token;
            showLoading(inspectionId, context);
            network.execute(() -> {
                try {
                    JSONObject payload = api.getInspection(inspectionId, session);
                    String resultImage = payload.isNull("result_image") ? "" : payload.optString("result_image");
                    boolean hasResult = !resultImage.isEmpty();
                    String quantities = "";
                    if (hasResult) {
                        JSONObject counts = payload.getJSONObject("detection_counts");
                        quantities = context.getString(R.string.return_result_counts,
                                counts.getInt("laptop"), counts.getInt("keyboard"), counts.getInt("mouse"));
                    }
                    Bitmap bitmap = downloadPhoto(inspectionId, resultImage, session, context,
                            PhotoPreview.PREVIEW_MAX_SIZE);
                    List<Detection> detections = new ArrayList<>();
                    List<Detection> candidates = readDetections(payload.optJSONArray("laptop_candidates"), context, true);
                    if (hasResult) {
                        detections.addAll(readDetections(payload.optJSONArray("detections"), context, false));
                        detections.addAll(candidates);
                    }
                    InspectionDetail result = new InspectionDetail(new InspectionRow(payload, context),
                            quantities, bitmap, hasResult, detections, candidates.size(),
                            ManualQuantityDialog.fromInspection(payload), payload.optBoolean("can_edit_quantities"));
                    main.post(() -> {
                        if (request == generation) {
                            screen.setValue(new Screen(rows, inspectionId, false, feedback, result));
                        }
                    });
                } catch (IOException | JSONException error) {
                    showFailure(request, inspectionId, error, context);
                }
            });
        }

        void saveQuantities(JSONObject values, Context context) {
            Screen active = current();
            if (active == null || active.loading || active.detail == null || !active.detail.canEditQuantities) {
                return;
            }
            int request = generation;
            String session = token;
            screen.setValue(new Screen(rows, active.inspectionId, true,
                    context.getString(R.string.return_quantities_saving), active.detail));
            network.execute(() -> {
                try {
                    api.saveManualQuantities(active.inspectionId, values, session);
                    main.post(() -> {
                        if (request == generation) {
                            loadDetail(active.inspectionId, context, context.getString(R.string.return_quantities_saved));
                        }
                    });
                } catch (IOException | JSONException error) {
                    main.post(() -> {
                        if (request != generation) {
                            return;
                        }
                        String feedback = ManualQuantityDialog.errorMessage(context, error);
                        if (error instanceof ReturnInspectionApi.HttpError
                                && ((ReturnInspectionApi.HttpError) error).code == 409) {
                            loadDetail(active.inspectionId, context, feedback);
                        } else {
                            screen.setValue(new Screen(rows, active.inspectionId, false, feedback, active.detail));
                        }
                    });
                }
            });
        }

        void selectDetection(Detection detection, Context context) {
            Screen active = current();
            if (active == null || active.detail == null || !active.detail.detections.contains(detection)) {
                return;
            }
            String label = context.getString(R.string.return_detection_selected, detection.label);
            if (originalPhoto != null) {
                focus.setValue(new DetectionFocus(detection, originalPhoto, false, label));
                return;
            }
            int request = generation;
            String session = token;
            focus.setValue(new DetectionFocus(detection, null, true, context.getString(R.string.return_detection_loading)));
            network.execute(() -> {
                try {
                    Bitmap original = downloadPhoto(active.inspectionId, "", session, context,
                            PhotoPreview.FOCUS_MAX_SIZE);
                    main.post(() -> {
                        if (request == generation) {
                            originalPhoto = original;
                            focus.setValue(new DetectionFocus(detection, original, false, label));
                        }
                    });
                } catch (IOException error) {
                    main.post(() -> {
                        if (request == generation) {
                            focus.setValue(new DetectionFocus(detection, null, false,
                                    context.getString(R.string.return_detection_error)));
                        }
                    });
                }
            });
        }

        private Bitmap downloadPhoto(int inspectionId, String resultImage, String session, Context context,
                                     int maxSize) throws IOException {
            File photo = File.createTempFile("inspection-", ".jpg", context.getCacheDir());
            try {
                api.downloadImage(inspectionId, resultImage, session, photo);
                return PhotoPreview.decode(photo, maxSize);
            } finally {
                photo.delete();
            }
        }

        private void clearFocus() {
            originalPhoto = null;
            focus.setValue(null);
        }

        private void showLoading(int inspectionId, Context context) {
            clearFocus();
            screen.setValue(new Screen(rows, inspectionId, true, context.getString(R.string.return_results_loading), null));
        }

        private void showFailure(int request, int inspectionId, Exception error, Context context) {
            main.post(() -> {
                if (request != generation) {
                    return;
                }
                String message = context.getString(R.string.return_results_error);
                if (error instanceof ReturnInspectionApi.HttpError) {
                    ReturnInspectionApi.HttpError http = (ReturnInspectionApi.HttpError) error;
                    if (http.code == 401) {
                        token = null;
                        rows = Collections.emptyList();
                    }
                    int label = http.login ? R.string.return_login_failed : R.string.return_results_http_error;
                    message = context.getString(label, http.code);
                }
                screen.setValue(new Screen(rows, inspectionId, false, message, null));
            });
        }

        @Override
        protected void onCleared() {
            generation++;
            network.shutdownNow();
        }
    }

    private static List<Detection> readDetections(JSONArray items, Context context, boolean candidate) {
        if (items == null) {
            return Collections.emptyList();
        }
        List<Detection> detections = new ArrayList<>();
        Map<String, Integer> occurrences = new HashMap<>();
        for (int index = 0; index < items.length(); index++) {
            JSONObject item = items.optJSONObject(index);
            if (item == null) {
                continue;
            }
            String kind = item.optString("label");
            int name;
            switch (kind) {
                case "laptop": name = R.string.return_detection_laptop; break;
                case "keyboard": name = R.string.return_detection_keyboard; break;
                case "mouse": name = R.string.return_detection_mouse; break;
                default: continue;
            }
            JSONArray bbox = item.optJSONArray("bbox");
            double confidence = item.optDouble("confidence");
            if (bbox == null || bbox.length() != 4 || !(confidence >= 0 && confidence <= 1)) {
                continue;
            }
            float left = (float) bbox.optDouble(0);
            float top = (float) bbox.optDouble(1);
            float right = (float) bbox.optDouble(2);
            float bottom = (float) bbox.optDouble(3);
            if (!(left >= 0 && left < right && right <= 1 && top >= 0 && top < bottom && bottom <= 1)) {
                continue;
            }
            int number = occurrences.merge(kind, 1, Integer::sum);
            String label = candidate
                    ? context.getString(R.string.return_laptop_candidate, number, 100 * confidence)
                    : context.getString(R.string.return_detection_entry, context.getString(name), number, confidence);
            detections.add(new Detection(label, left, top, right, bottom));
        }
        return detections;
    }

    private static final class InspectionRow {
        final int id;
        final int loan;
        final boolean checkout;
        final String label;

        InspectionRow(JSONObject item, Context context) throws JSONException {
            id = item.getInt("id");
            loan = item.getInt("loan");
            checkout = "checkout".equals(item.optString("operation"));
            String status = item.optBoolean("confirmed")
                    ? context.getString(checkout ? R.string.checkout_confirmed : R.string.return_confirmed)
                    : item.getString("status_display");
            label = context.getString(R.string.return_results_row,
                    id, loan, context.getString(checkout ? R.string.checkout_label : R.string.return_label),
                    status);
        }

        boolean matches(String query) {
            return query.isEmpty() || String.valueOf(id).contains(query)
                    || String.valueOf(loan).contains(query);
        }

        @Override
        public String toString() {
            return label;
        }
    }

    private static final class Screen {
        final List<InspectionRow> rows;
        final int inspectionId;
        final boolean loading;
        final String message;
        final InspectionDetail detail;

        Screen(List<InspectionRow> rows, int inspectionId, boolean loading, String message, InspectionDetail detail) {
            this.rows = rows;
            this.inspectionId = inspectionId;
            this.loading = loading;
            this.message = message;
            this.detail = detail;
        }
    }

    private static final class InspectionDetail {
        final InspectionRow row;
        final String quantities;
        final Bitmap image;
        final boolean hasResult;
        final List<Detection> detections;
        final int laptopCandidateCount;
        final JSONObject manualQuantities;
        final boolean canEditQuantities;

        InspectionDetail(InspectionRow row, String quantities, Bitmap image, boolean hasResult,
                         List<Detection> detections, int laptopCandidateCount,
                         JSONObject manualQuantities, boolean canEditQuantities) {
            this.row = row;
            this.quantities = quantities;
            this.image = image;
            this.hasResult = hasResult;
            this.detections = detections;
            this.laptopCandidateCount = laptopCandidateCount;
            this.manualQuantities = manualQuantities;
            this.canEditQuantities = canEditQuantities;
        }
    }

    private static final class Detection {
        final String label;
        final float left;
        final float top;
        final float right;
        final float bottom;

        Detection(String label, float left, float top, float right, float bottom) {
            this.label = label;
            this.left = left;
            this.top = top;
            this.right = right;
            this.bottom = bottom;
        }
    }

    private static final class DetectionFocus {
        final Detection detection;
        final Bitmap original;
        final boolean loading;
        final String message;

        DetectionFocus(Detection detection, Bitmap original, boolean loading, String message) {
            this.detection = detection;
            this.original = original;
            this.loading = loading;
            this.message = message;
        }
    }
}
