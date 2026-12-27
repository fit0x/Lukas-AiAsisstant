package app.lukas.phone;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import java.nio.charset.StandardCharsets;
import java.security.KeyStore;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Settings. The Gemini key and the pairing code are encrypted with a key that never leaves the phone. */
final class Store {
    private final SharedPreferences prefs;

    Store(Context c) { prefs = c.getSharedPreferences("lukas", Context.MODE_PRIVATE); }

    String get(String name, String otherwise) {
        String v = prefs.getString(name, "");
        return v.isEmpty() ? otherwise : v;
    }

    void put(String name, String value) { prefs.edit().putString(name, value).apply(); }

    String secret(String name) {
        String v = prefs.getString(name, "");
        if (v.isEmpty()) return "";
        try {
            byte[] all = Base64.decode(v, Base64.NO_WRAP);
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, all, 0, 12));
            return new String(c.doFinal(all, 12, all.length - 12), StandardCharsets.UTF_8);
        } catch (Exception e) {
            return "";
        }
    }

    void putSecret(String name, String value) {
        if (value.isEmpty()) {
            put(name, "");
            return;
        }
        try {
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE, key());
            byte[] iv = c.getIV(), box = c.doFinal(value.getBytes(StandardCharsets.UTF_8));
            byte[] all = new byte[iv.length + box.length];
            System.arraycopy(iv, 0, all, 0, iv.length);
            System.arraycopy(box, 0, all, iv.length, box.length);
            put(name, Base64.encodeToString(all, Base64.NO_WRAP));
        } catch (Exception e) {
            throw new IllegalStateException("Could not save securely: " + e.getMessage());
        }
    }

    private static SecretKey key() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (!ks.containsAlias("lukas")) {
            KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
            g.init(new KeyGenParameterSpec.Builder("lukas",
                    KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            return g.generateKey();
        }
        return (SecretKey) ks.getKey("lukas", null);
    }
}
