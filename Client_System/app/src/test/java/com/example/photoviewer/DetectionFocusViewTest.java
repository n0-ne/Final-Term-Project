package com.example.photoviewer;

import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class DetectionFocusViewTest {
    @Test
    public void centersTargetWhenPossibleAndKeepsViewportWithinImageEdges() {
        assertEquals(-210f, DetectionFocusView.placeImage(300f, 900f, 360f), 0.01f);
        assertEquals(0f, DetectionFocusView.placeImage(300f, 900f, 50f), 0.01f);
        assertEquals(-600f, DetectionFocusView.placeImage(300f, 900f, 875f), 0.01f);
        assertEquals(60f, DetectionFocusView.placeImage(300f, 180f, 50f), 0.01f);
    }
}
