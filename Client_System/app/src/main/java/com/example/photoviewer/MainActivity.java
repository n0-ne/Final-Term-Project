package com.example.photoviewer;

import android.content.Intent;
import android.content.res.Configuration;
import android.os.Bundle;
import android.view.View;

import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

public class MainActivity extends AppCompatActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        View root = findViewById(R.id.main_screen);
        int padding = root.getPaddingLeft();
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            view.setPadding(padding + bars.left, padding + bars.top,
                    padding + bars.right, padding + bars.bottom);
            return insets;
        });
        int nightMode = getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK;
        WindowCompat.getInsetsController(getWindow(), root)
                .setAppearanceLightStatusBars(nightMode != Configuration.UI_MODE_NIGHT_YES);

        findViewById(R.id.btn_checkout_capture).setOnClickListener(view ->
                startActivity(new Intent(this, ReturnCaptureActivity.class)
                        .putExtra(ReturnCaptureActivity.EXTRA_CHECKOUT, true)));
        findViewById(R.id.btn_return_capture).setOnClickListener(view ->
                startActivity(new Intent(this, ReturnCaptureActivity.class)));
        findViewById(R.id.btn_return_results).setOnClickListener(view ->
                startActivity(new Intent(this, ReturnResultsActivity.class)));
    }
}
