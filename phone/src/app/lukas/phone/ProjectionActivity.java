package app.lukas.phone;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/** An invisible step: Android hands out screen recording only to an Activity. */
public final class ProjectionActivity extends Activity {
    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        if (saved != null) return;
        try {
            startActivityForResult(Recorder.consent(this), 1);
        } catch (RuntimeException e) {
            finish();
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        LukasService s = LukasService.instance;
        if (s != null && result == RESULT_OK && data != null) s.recorder.start(result, data);
        finish();
        overridePendingTransition(0, 0);
    }
}
