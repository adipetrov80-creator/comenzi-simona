import os
import re
import shutil
from PIL import Image, ImageDraw

# 1. Apply custom icon.png across all Android mipmap densities
if os.path.exists("icon.png"):
    res_dir = os.path.join("android", "app", "src", "main", "res")
    anydpi = os.path.join(res_dir, "mipmap-anydpi-v26")
    if os.path.exists(anydpi):
        shutil.rmtree(anydpi)

    img = Image.open("icon.png").convert("RGBA")
    w, h = img.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    img = img.crop((left, top, left + side, top + side))

    sizes = {
        "mipmap-mdpi": 48,
        "mipmap-hdpi": 72,
        "mipmap-xhdpi": 96,
        "mipmap-xxhdpi": 144,
        "mipmap-xxxhdpi": 192,
    }

    for folder, sz in sizes.items():
        target_dir = os.path.join(res_dir, folder)
        os.makedirs(target_dir, exist_ok=True)
        sq = img.resize((sz, sz), Image.LANCZOS)
        sq.save(os.path.join(target_dir, "ic_launcher.png"), "PNG")

        mask = Image.new("L", (sz, sz), 0)
        draw = ImageDraw.Draw(mask)
        draw.ellipse((0, 0, sz - 1, sz - 1), fill=255)
        rnd = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
        rnd.paste(sq, (0, 0), mask)
        rnd.save(os.path.join(target_dir, "ic_launcher_round.png"), "PNG")

    print("Iconita a fost aplicata pe toate rezolutiile Android.")

# 1b. Patch AndroidManifest.xml to declare package visibility (<queries>) for Facebook & Messenger on Android 11+
manifest_path = os.path.join("android", "app", "src", "main", "AndroidManifest.xml")
if os.path.exists(manifest_path):
    with open(manifest_path, "r", encoding="utf-8") as mf:
        manifest_xml = mf.read()
    queries_block = '''    <queries>
        <package android:name="com.facebook.katana" />
        <package android:name="com.facebook.orca" />
        <package android:name="com.facebook.mlite" />
    </queries>'''
    if "com.facebook.katana" not in manifest_xml:
        if "</manifest>" in manifest_xml:
            manifest_xml = manifest_xml.replace("</manifest>", queries_block + "\n</manifest>", 1)
            with open(manifest_path, "w", encoding="utf-8") as mf:
                mf.write(manifest_xml)
            print("AndroidManifest.xml actualizat cu <queries> pentru Facebook si Messenger.")

# 2. Patch MainActivity.java:
#    - AndroidPrint: native ISO A4 Print / Save as PDF
#    - AndroidNav: native external Intent launch (WhatsApp, Messenger, Facebook, Dialer) keeping app alive
#    - Smart Android Back button: goes back in app / closes modals / double-tap to exit
main_activity_path = os.path.join(
    "android", "app", "src", "main", "java",
    "ro", "cofetariasimona", "comenzi", "MainActivity.java"
)
os.makedirs(os.path.dirname(main_activity_path), exist_ok=True)

main_activity_java = """package ro.cofetariasimona.comenzi;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebView;
import android.widget.Toast;
import androidx.activity.OnBackPressedCallback;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    private long lastBackPressTime = 0;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (getBridge() != null && getBridge().getWebView() != null) {
            WebView webView = getBridge().getWebView();
            webView.addJavascriptInterface(new PrintBridge(), "AndroidPrint");
            webView.addJavascriptInterface(new NavBridge(), "AndroidNav");
        }

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView webView = (getBridge() != null) ? getBridge().getWebView() : null;
                if (webView != null && webView.canGoBack()) {
                    webView.goBack();
                    return;
                }
                if (webView != null) {
                    webView.evaluateJavascript(
                        "(function(){ return typeof window.handleAndroidBack === 'function' ? window.handleAndroidBack() : 'exit'; })()",
                        new ValueCallback<String>() {
                            @Override
                            public void onReceiveValue(String value) {
                                if (value != null && value.contains("handled")) {
                                    return;
                                }
                                long now = System.currentTimeMillis();
                                if (now - lastBackPressTime < 2000) {
                                    finish();
                                } else {
                                    lastBackPressTime = now;
                                    Toast.makeText(
                                        MainActivity.this,
                                        "Apasă încă o dată Înapoi pentru a ieși",
                                        Toast.LENGTH_SHORT
                                    ).show();
                                }
                            }
                        }
                    );
                } else {
                    finish();
                }
            }
        });
    }

    private class NavBridge {
        private boolean tryStart(Intent intent) {
            try {
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                if (intent.resolveActivity(getPackageManager()) != null) {
                    startActivity(intent);
                    return true;
                }
            } catch (Exception ignored) {}
            try {
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(intent);
                return true;
            } catch (Exception ignored) {
                return false;
            }
        }

        @JavascriptInterface
        public void openExternal(final String url) {
            openExternalApp(url, "");
        }

        private void copyToClipboard(String text) {
            try {
                ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                if (cm != null) {
                    cm.setPrimaryClip(ClipData.newPlainText("nume", text));
                }
            } catch (Exception ignored) {}
        }

        private boolean launchPackage(String pkg) {
            try {
                Intent launch = getPackageManager().getLaunchIntentForPackage(pkg);
                if (launch == null) return false;
                launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(launch);
                return true;
            } catch (Exception e) {
                return false;
            }
        }

        @JavascriptInterface
        public void openMessengerSearch(final String query, final String fallbackUrl) {
            final String q = (query != null) ? query.trim() : "";
            final String fbUrl = (fallbackUrl != null && !fallbackUrl.trim().isEmpty())
                ? fallbackUrl.trim()
                : ("https://www.facebook.com/search/people/?q=" + Uri.encode(q));
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    if (!q.isEmpty()) copyToClipboard(q);

                    // 1) Aplicatia Messenger (sau Messenger Lite)
                    if (launchPackage("com.facebook.orca") || launchPackage("com.facebook.mlite")) {
                        Toast.makeText(
                            MainActivity.this,
                            "Nume copiat. Lipește-l în căutarea din Messenger.",
                            Toast.LENGTH_LONG
                        ).show();
                        return;
                    }

                    // 2) Aplicatia Facebook, direct pe cautare
                    if (!q.isEmpty()) {
                        Intent i1 = new Intent(Intent.ACTION_VIEW, Uri.parse("fb://search?q=" + Uri.encode(q)));
                        i1.setPackage("com.facebook.katana");
                        if (tryStart(i1)) return;
                    }
                    Intent i2 = new Intent(Intent.ACTION_VIEW, Uri.parse("fb://facewebmodal/f?href=" + Uri.encode(fbUrl)));
                    i2.setPackage("com.facebook.katana");
                    if (tryStart(i2)) return;

                    // 3) Ultima solutie: browser
                    if (!tryStart(new Intent(Intent.ACTION_VIEW, Uri.parse(fbUrl)))) {
                        Toast.makeText(
                            MainActivity.this,
                            "Nu am putut deschide Messenger sau Facebook.",
                            Toast.LENGTH_SHORT
                        ).show();
                    }
                }
            });
        }

        @JavascriptInterface
        public void openFacebookSearch(final String query, final String fallbackUrl) {
            final String q = (query != null) ? query.trim() : "";
            final String fbUrl = (fallbackUrl != null && !fallbackUrl.trim().isEmpty())
                ? fallbackUrl.trim()
                : ("https://www.facebook.com/search/people/?q=" + Uri.encode(q));
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    if (!q.isEmpty()) {
                        Intent i1 = new Intent(Intent.ACTION_VIEW, Uri.parse("fb://search?q=" + Uri.encode(q)));
                        i1.setPackage("com.facebook.katana");
                        if (tryStart(i1)) return;

                        Intent i2 = new Intent(Intent.ACTION_VIEW, Uri.parse("fb://search?q=" + Uri.encode(q)));
                        if (tryStart(i2)) return;
                    }

                    Intent i3 = new Intent(Intent.ACTION_VIEW, Uri.parse("fb://facewebmodal/f?href=" + Uri.encode(fbUrl)));
                    i3.setPackage("com.facebook.katana");
                    if (tryStart(i3)) return;

                    Intent i4 = new Intent(Intent.ACTION_VIEW, Uri.parse(fbUrl));
                    i4.setPackage("com.facebook.katana");
                    if (tryStart(i4)) return;

                    if (!tryStart(new Intent(Intent.ACTION_VIEW, Uri.parse(fbUrl)))) {
                        Toast.makeText(
                            MainActivity.this,
                            "Nu am putut deschide Facebook.",
                            Toast.LENGTH_SHORT
                        ).show();
                    }
                }
            });
        }

        @JavascriptInterface
        public void openExternalApp(final String url, final String appHint) {
            if (url == null || url.trim().isEmpty()) return;
            final String cleanUrl = url.trim();
            final String hint = (appHint != null) ? appHint.trim().toLowerCase() : "";
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    Uri uri = Uri.parse(cleanUrl);
                    String lower = cleanUrl.toLowerCase();
                    boolean isFb = "facebook".equals(hint) || lower.contains("facebook.com") || lower.contains("fb.com") || lower.contains("fb.me");
                    boolean isMsg = "messenger".equals(hint) || lower.contains("m.me") || lower.contains("messenger.com");

                    if (isMsg) {
                        Intent msgPkg = new Intent(Intent.ACTION_VIEW, uri);
                        msgPkg.setPackage("com.facebook.orca");
                        if (tryStart(msgPkg)) return;
                    }

                    if (isFb) {
                        Intent fbScheme = new Intent(Intent.ACTION_VIEW, Uri.parse("fb://facewebmodal/f?href=" + Uri.encode(cleanUrl)));
                        fbScheme.setPackage("com.facebook.katana");
                        if (tryStart(fbScheme)) return;

                        Intent fbSchemeNoPkg = new Intent(Intent.ACTION_VIEW, Uri.parse("fb://facewebmodal/f?href=" + Uri.encode(cleanUrl)));
                        if (tryStart(fbSchemeNoPkg)) return;

                        Intent fbPkg = new Intent(Intent.ACTION_VIEW, uri);
                        fbPkg.setPackage("com.facebook.katana");
                        if (tryStart(fbPkg)) return;
                    }

                    if (!tryStart(new Intent(Intent.ACTION_VIEW, uri))) {
                        Toast.makeText(
                            MainActivity.this,
                            "Nu am găsit aplicația necesară pentru acest link.",
                            Toast.LENGTH_SHORT
                        ).show();
                    }
                }
            });
        }
    }

    private class PrintBridge {
        @JavascriptInterface
        public void printPage(final String jobName) {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    if (getBridge() == null) return;
                    WebView webView = getBridge().getWebView();
                    if (webView == null) return;
                    PrintManager printManager = (PrintManager) getSystemService(Context.PRINT_SERVICE);
                    if (printManager == null) return;
                    String title = (jobName != null && !jobName.trim().isEmpty())
                        ? jobName.trim()
                        : "Comenzi_Simona_A4";
                    PrintDocumentAdapter adapter = webView.createPrintDocumentAdapter(title);
                    PrintAttributes attrs = new PrintAttributes.Builder()
                        .setMediaSize(PrintAttributes.MediaSize.ISO_A4)
                        .build();
                    printManager.print(title, adapter, attrs);
                }
            });
        }
    }
}
"""

with open(main_activity_path, "w", encoding="utf-8") as f:
    f.write(main_activity_java)

print("MainActivity.java actualizat cu AndroidPrint, AndroidNav si buton Back inteligent.")
