package com.example.photoviewer;

import android.content.Context;
import android.text.InputType;
import android.view.WindowManager;
import android.widget.EditText;
import android.widget.LinearLayout;

import androidx.appcompat.app.AlertDialog;

import java.util.function.BiConsumer;

final class ReturnLoginDialog {
    private ReturnLoginDialog() {
    }

    static void show(Context context, int actionLabel, BiConsumer<String, String> submit) {
        LinearLayout fields = new LinearLayout(context);
        fields.setOrientation(LinearLayout.VERTICAL);
        int padding = Math.round(24 * context.getResources().getDisplayMetrics().density);
        fields.setPadding(padding, 0, padding, 0);

        EditText username = new EditText(context);
        username.setSingleLine(true);
        username.setHint(R.string.return_username);
        username.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_NORMAL);
        EditText password = new EditText(context);
        password.setSingleLine(true);
        password.setHint(R.string.return_password);
        password.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        fields.addView(username);
        fields.addView(password);

        AlertDialog dialog = new AlertDialog.Builder(context).setTitle(R.string.return_login).setView(fields)
                .setNegativeButton(android.R.string.cancel, null).setPositiveButton(actionLabel, null).create();
        dialog.setOnShowListener(ignored -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
            String account = username.getText().toString().trim();
            String secret = password.getText().toString();
            if (account.isEmpty()) {
                username.setError(context.getString(R.string.return_required));
                return;
            }
            if (secret.isEmpty()) {
                password.setError(context.getString(R.string.return_required));
                return;
            }
            password.getText().clear();
            submit.accept(account, secret);
            dialog.dismiss();
        }));
        dialog.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        dialog.show();
    }
}
