package com.example.photoviewer;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.view.View;

public final class DetectionFocusView extends View {
    private static final float CONTEXT_MARGIN = 1.45f;
    private static final float MAX_ZOOM = 4f;

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final RectF imageBounds = new RectF();
    private final RectF box = new RectF();
    private final float density;
    private Bitmap original;

    public DetectionFocusView(Context context, AttributeSet attrs) {
        super(context, attrs);
        density = getResources().getDisplayMetrics().density;
    }

    void show(Bitmap original, float left, float top, float right, float bottom) {
        this.original = original;
        if (original != null) {
            box.set(left * original.getWidth(), top * original.getHeight(),
                    right * original.getWidth(), bottom * original.getHeight());
        }
        invalidate();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        if (original == null) {
            return;
        }

        float width = getWidth();
        float height = getHeight();
        float fit = Math.min(width / original.getWidth(), height / original.getHeight());
        float focus = Math.min(width / (box.width() * CONTEXT_MARGIN),
                height / (box.height() * CONTEXT_MARGIN));
        float scale = Math.max(fit, Math.min(focus, fit * MAX_ZOOM));
        float scaledWidth = original.getWidth() * scale;
        float scaledHeight = original.getHeight() * scale;
        float x = placeImage(width, scaledWidth, box.centerX() * scale);
        float y = placeImage(height, scaledHeight, box.centerY() * scale);

        paint.setStyle(Paint.Style.FILL);
        paint.setColor(Color.WHITE);
        imageBounds.set(x, y, x + scaledWidth, y + scaledHeight);
        canvas.drawBitmap(original, null, imageBounds, paint);

        float left = x + box.left * scale;
        float top = y + box.top * scale;
        float right = x + box.right * scale;
        float bottom = y + box.bottom * scale;
        paint.setStyle(Paint.Style.STROKE);
        paint.setColor(Color.BLACK);
        paint.setStrokeWidth(5 * density);
        canvas.drawRect(left, top, right, bottom, paint);
        paint.setColor(0xffffd740);
        paint.setStrokeWidth(3 * density);
        canvas.drawRect(left, top, right, bottom, paint);
    }

    static float placeImage(float viewport, float scaledImage, float target) {
        if (scaledImage <= viewport) {
            return (viewport - scaledImage) / 2f;
        }
        return Math.max(viewport - scaledImage, Math.min(0, viewport / 2f - target));
    }
}
