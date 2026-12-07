package com.example.photoviewer;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.ImageDecoder;
import android.os.Build;

import java.io.File;
import java.io.IOException;

final class PhotoPreview {
    private static final int MAX_SIZE = 1024;

    private PhotoPreview() {
    }

    static String supportedMimeType(File photo) {
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(photo.getPath(), options);
        String mimeType = options.outMimeType;
        return "image/jpeg".equals(mimeType) || "image/png".equals(mimeType)
                || "image/webp".equals(mimeType) ? mimeType : null;
    }

    static Bitmap decode(File photo) throws IOException {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            return ImageDecoder.decodeBitmap(ImageDecoder.createSource(photo), (decoder, info, source) -> {
                int width = info.getSize().getWidth();
                int height = info.getSize().getHeight();
                int longest = Math.max(width, height);
                if (longest > MAX_SIZE) {
                    decoder.setTargetSize(Math.max(1, width * MAX_SIZE / longest),
                            Math.max(1, height * MAX_SIZE / longest));
                }
            });
        }
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(photo.getPath(), options);
        options.inJustDecodeBounds = false;
        options.inSampleSize = 1;
        while (Math.max(options.outWidth, options.outHeight) / options.inSampleSize > MAX_SIZE) {
            options.inSampleSize *= 2;
        }
        Bitmap bitmap = BitmapFactory.decodeFile(photo.getPath(), options);
        if (bitmap == null) {
            throw new IOException("Cannot decode return photo");
        }
        return bitmap;
    }
}
