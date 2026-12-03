package ca.mlsoft.latencycam;

import android.content.ContentResolver;
import android.content.UriPermission;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.MediaStore;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.text.ParseException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The runs saved in Download/LatencyCam, for browsing and deleting on the Results tab. A run is a recording's video
 * and timing file, and once analyzed its report and summary.
 *
 * The app can list and delete the files it saved itself without any permission. Files saved by an earlier install of
 * the app are no longer its own, so those are reached through the folder the user picked once with the system's
 * folder picker.
 */
final class SavedResults {
    static final String FOLDER = "Download/LatencyCam";
    static final String VIDEO = ".mp4";
    static final String TIMING = ".camera.json";
    static final String REPORT = ".report.html";
    static final String SUMMARY = ".summary.json";
    private static final String[] SUFFIXES = {VIDEO, TIMING, REPORT, SUMMARY};
    private static final String EXTERNAL_STORAGE = "com.android.externalstorage.documents";
    /** The folder the picker should be pointed at: Download/LatencyCam on the phone's own storage. */
    static final String FOLDER_DOCUMENT_ID = "primary:" + FOLDER;
    static final Uri FOLDER_DOCUMENT = DocumentsContract.buildDocumentUri(EXTERNAL_STORAGE, FOLDER_DOCUMENT_ID);
    /** Recordings are named TEST_yyyyMMdd-HHmmss. */
    private static final Pattern NAME = Pattern.compile("(.*)_(\\d{8}-\\d{6})");

    /** One recording and what was made from it. */
    static final class Run {
        /** The recording's name, without extension. */
        final String name;
        /** The test name it was recorded with, or "" for none. */
        String testName;
        /** When it was recorded, or when its newest file was saved if the name doesn't say. */
        Date date;
        Uri video;
        Uri timing;
        Uri report;
        Uri summary;
        /** Every file of the run, to delete it. */
        final List<Uri> files = new ArrayList<>();
        long bytes;
        /** The headline numbers, or null when no summary was saved with the report. */
        String headline;

        Run(String name) {
            this.name = name;
        }
    }

    private SavedResults() {
    }

    /**
     * Find the saved runs. Reads files, so call it off the main thread.
     *
     * @param resolver Content resolver.
     * @param tree The Download/LatencyCam folder the user picked, or null.
     * @return Newest first.
     */
    static List<Run> load(ContentResolver resolver, Uri tree) {
        Map<String, Run> runs = new HashMap<>();
        Set<String> seen = new HashSet<>();
        listOwn(resolver, runs, seen);
        if (tree != null) {
            listTree(resolver, tree, runs, seen);
        }
        List<Run> list = new ArrayList<>(runs.values());
        for (Run run : list) {
            Matcher matcher = NAME.matcher(run.name);
            if (matcher.matches()) {
                run.testName = matcher.group(1);
                try {
                    run.date = new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).parse(matcher.group(2));
                } catch (ParseException ignored) {
                    // Keep the files' date
                }
            } else {
                run.testName = run.name;
            }
            // Recordings made without a test name are called "latency"
            if ("latency".equals(run.testName)) {
                run.testName = "";
            }
            if (run.summary != null) {
                run.headline = headline(resolver, run.summary);
            }
        }
        list.sort((a, b) -> b.date.compareTo(a.date));
        return list;
    }

    /**
     * @param resolver Content resolver.
     * @param tree A folder picked earlier.
     * @return Whether the app still holds its permission to read and delete in it.
     */
    static boolean canUse(ContentResolver resolver, Uri tree) {
        for (UriPermission permission : resolver.getPersistedUriPermissions()) {
            if (permission.getUri().equals(tree) && permission.isReadPermission() && permission.isWritePermission()) {
                return true;
            }
        }
        return false;
    }

    /**
     * Delete runs' files. Does file work, so call it off the main thread.
     *
     * @param resolver Content resolver.
     * @param runs The runs.
     * @return How many files couldn't be deleted.
     */
    static int delete(ContentResolver resolver, List<Run> runs) {
        int failed = 0;
        for (Run run : runs) {
            for (Uri file : run.files) {
                try {
                    // Files from the picked folder are documents; the app's own come from MediaStore
                    boolean deleted = EXTERNAL_STORAGE.equals(file.getAuthority())
                        ? DocumentsContract.deleteDocument(resolver, file)
                        : resolver.delete(file, null, null) > 0;
                    if (!deleted) {
                        failed++;
                    }
                } catch (IOException | RuntimeException e) {
                    failed++;
                }
            }
        }
        return failed;
    }

    /** The files this install of the app saved, which MediaStore shows it without a permission. */
    private static void listOwn(ContentResolver resolver, Map<String, Run> runs, Set<String> seen) {
        Uri collection = MediaStore.Downloads.EXTERNAL_CONTENT_URI;
        String[] projection = {MediaStore.MediaColumns._ID, MediaStore.MediaColumns.DISPLAY_NAME, MediaStore.MediaColumns.DATE_MODIFIED,
            MediaStore.MediaColumns.SIZE};
        try (Cursor cursor = resolver.query(collection, projection, MediaStore.MediaColumns.RELATIVE_PATH + " = ?", new String[] {FOLDER + "/"}, null)) {
            if (cursor == null) {
                return;
            }
            while (cursor.moveToNext()) {
                String displayName = cursor.getString(1);
                Uri uri = Uri.withAppendedPath(collection, String.valueOf(cursor.getLong(0)));
                if (add(runs, displayName, uri, cursor.getLong(2) * 1000, cursor.getLong(3))) {
                    seen.add(displayName);
                }
            }
        } catch (RuntimeException ignored) {
            // Storage unavailable: list nothing
        }
    }

    /** Every file in the folder the user picked, other than those MediaStore already showed. */
    private static void listTree(ContentResolver resolver, Uri tree, Map<String, Run> runs, Set<String> seen) {
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree));
        String[] projection = {DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_LAST_MODIFIED, DocumentsContract.Document.COLUMN_SIZE};
        try (Cursor cursor = resolver.query(children, projection, null, null, null)) {
            if (cursor == null) {
                return;
            }
            while (cursor.moveToNext()) {
                String displayName = cursor.getString(1);
                if (!seen.contains(displayName)) {
                    add(runs, displayName, DocumentsContract.buildDocumentUriUsingTree(tree, cursor.getString(0)), cursor.getLong(2), cursor.getLong(3));
                }
            }
        } catch (RuntimeException ignored) {
            // The folder is gone, or the permission was taken back: list only the app's own
        }
    }

    /** @return Whether the file belongs to a run. */
    private static boolean add(Map<String, Run> runs, String displayName, Uri uri, long modifiedMs, long bytes) {
        if (displayName == null) {
            return false;
        }
        for (String suffix : SUFFIXES) {
            if (displayName.endsWith(suffix)) {
                String name = displayName.substring(0, displayName.length() - suffix.length());
                Run run = runs.get(name);
                if (run == null) {
                    run = new Run(name);
                    runs.put(name, run);
                }
                switch (suffix) {
                    case VIDEO:
                        run.video = uri;
                        break;
                    case TIMING:
                        run.timing = uri;
                        break;
                    case REPORT:
                        run.report = uri;
                        break;
                    default:
                        run.summary = uri;
                        break;
                }
                run.files.add(uri);
                run.bytes += bytes;
                Date modified = new Date(modifiedMs);
                if (run.date == null || modified.after(run.date)) {
                    run.date = modified;
                }
                return true;
            }
        }
        return false;
    }

    /** The host present → photon medians from a saved summary, on one line. */
    private static String headline(ContentResolver resolver, Uri summaryUri) {
        try (InputStream in = resolver.openInputStream(summaryUri)) {
            if (in == null) {
                return null;
            }
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            int read;
            while ((read = in.read(buffer)) > 0) {
                out.write(buffer, 0, read);
            }
            JSONObject summary = new JSONObject(out.toString(StandardCharsets.UTF_8.name()));
            JSONObject flips = summary.optJSONObject("flips");
            JSONObject frames = summary.optJSONObject("frames");
            List<String> parts = new ArrayList<>();
            if (flips != null) {
                parts.add(String.format(Locale.US, "flips %.2f", flips.optDouble("median")));
            }
            if (frames != null) {
                parts.add(String.format(Locale.US, "every frame %.2f", frames.optDouble("median")));
            }
            return parts.isEmpty() ? null : String.join(", ", parts) + " ms";
        } catch (IOException | JSONException | RuntimeException e) {
            return null;
        }
    }
}
