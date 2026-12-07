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
import java.util.List;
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
    private ImageView image;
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
        image = findViewById(R.id.return_result_photo);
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
        heading.setText(showDetail ? R.string.return_result_title : R.string.return_results_title);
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
            return;
        }
        metadata.setText(result.row.label);
        quantities.setVisibility(result.hasResult ? View.VISIBLE : View.GONE);
        quantities.setText(result.quantities);
        image.setContentDescription(getString(result.hasResult ? R.string.return_result_image : R.string.return_original_image));
        image.setImageBitmap(result.image);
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
                    File photo = File.createTempFile("inspection-", ".jpg", context.getCacheDir());
                    Bitmap bitmap;
                    try {
                        api.downloadImage(inspectionId, resultImage, session, photo);
                        bitmap = PhotoPreview.decode(photo);
                    } finally {
                        photo.delete();
                    }
                    InspectionDetail result = new InspectionDetail(new InspectionRow(payload, context),
                            quantities, bitmap, hasResult);
                    main.post(() -> {
                        if (request == generation) {
                            screen.setValue(new Screen(rows, inspectionId, false, "", result));
                        }
                    });
                } catch (IOException | JSONException error) {
                    showFailure(request, inspectionId, error, context);
                }
            });
        }

        private void showLoading(int inspectionId, Context context) {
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

    private static final class InspectionRow {
        final int id;
        final int loan;
        final String label;

        InspectionRow(JSONObject item, Context context) throws JSONException {
            id = item.getInt("id");
            loan = item.getInt("loan");
            label = context.getString(R.string.return_results_row,
                    id, loan, item.getString("status_display"));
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

        InspectionDetail(InspectionRow row, String quantities, Bitmap image, boolean hasResult) {
            this.row = row;
            this.quantities = quantities;
            this.image = image;
            this.hasResult = hasResult;
        }
    }
}
