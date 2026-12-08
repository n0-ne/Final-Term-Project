package com.example.photoviewer;

import android.content.Context;
import android.text.InputType;
import android.text.TextUtils;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

final class ManualQuantityDialog {
    private static final String[] KEYS = {"laptop", "keyboard", "mouse", "vr_headset"};
    private static final int[] LABELS = {R.string.return_detection_laptop, R.string.return_detection_keyboard,
            R.string.return_detection_mouse, R.string.return_detection_vr};

    static JSONObject fromInspection(JSONObject payload) {
        JSONObject quantities = payload.optJSONObject("manual_quantities");
        return quantities == null ? new JSONObject() : quantities;
    }

    static void show(Context context, JSONObject current, Consumer<JSONObject> save) {
        ScrollView scroll = new ScrollView(context);
        LinearLayout fields = new LinearLayout(context);
        fields.setOrientation(LinearLayout.VERTICAL);
        int padding = Math.round(24 * context.getResources().getDisplayMetrics().density);
        fields.setPadding(padding, 0, padding, 0);
        scroll.addView(fields);
        EditText[] inputs = new EditText[KEYS.length];
        for (int index = 0; index < KEYS.length; index++) {
            EditText input = new EditText(context);
            input.setId(android.view.View.generateViewId());
            input.setInputType(InputType.TYPE_CLASS_NUMBER);
            input.setSingleLine(true);
            input.setText(current.optString(KEYS[index], ""));
            TextView label = new TextView(context);
            label.setText(LABELS[index]);
            label.setLabelFor(input.getId());
            fields.addView(label);
            fields.addView(input);
            inputs[index] = input;
        }
        AlertDialog dialog = new AlertDialog.Builder(context)
                .setTitle(R.string.return_edit_quantities)
                .setView(scroll)
                .setNegativeButton(android.R.string.cancel, null)
                .setPositiveButton(R.string.return_save_quantities, null)
                .create();
        TextView help = new TextView(context);
        help.setText(R.string.return_quantities_help);
        fields.addView(help, 0);
        dialog.setOnShowListener(event -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
            JSONObject quantities = new JSONObject();
            for (int index = 0; index < inputs.length; index++) {
                EditText input = inputs[index];
                String text = input.getText().toString().trim();
                if (text.isEmpty()) {
                    continue;
                }
                try {
                    int amount = Integer.parseInt(text);
                    if (amount < 0) {
                        throw new NumberFormatException();
                    }
                    quantities.put(KEYS[index], amount);
                } catch (NumberFormatException | JSONException error) {
                    input.setError(context.getString(R.string.return_quantity_invalid));
                    input.requestFocus();
                    return;
                }
            }
            save.accept(quantities);
            dialog.dismiss();
        }));
        dialog.show();
    }

    static String summarize(Context context, JSONObject quantities) {
        List<String> items = new ArrayList<>();
        for (int index = 0; index < KEYS.length; index++) {
            if (quantities.has(KEYS[index])) {
                items.add(context.getString(R.string.return_manual_quantity,
                        context.getString(LABELS[index]), quantities.optInt(KEYS[index])));
            }
        }
        return items.isEmpty() ? "" : context.getString(R.string.return_manual_quantities, TextUtils.join(" · ", items));
    }

    static String errorMessage(Context context, Exception error) {
        if (error instanceof ReturnInspectionApi.HttpError) {
            ReturnInspectionApi.HttpError http = (ReturnInspectionApi.HttpError) error;
            if (http.code == 400) {
                return context.getString(R.string.return_quantity_limit);
            }
            if (http.code == 409) {
                return context.getString(R.string.return_quantities_locked);
            }
            if (http.login || http.code == 401) {
                return context.getString(R.string.return_login_failed, http.code);
            }
        }
        return context.getString(R.string.return_quantities_error);
    }
}
