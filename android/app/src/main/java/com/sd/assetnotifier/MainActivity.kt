package com.sd.assetnotifier

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.text.InputType
import android.text.InputFilter
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.widget.doAfterTextChanged
import kotlin.concurrent.thread

/**
 * The sign-in, the pairing that comes before it, the Temporary Own Password
 * change, the Pending screen and the History screen, one layout at a time.
 *
 * Every request runs on a background thread and comes back through [later];
 * a 401 that means the Mobile Session is gone, from whichever screen, returns
 * here to sign-in with the token forgotten.
 *
 * A session that reaches the Pending screen starts [PollService], and every
 * way out of the session stops it.
 */
class MainActivity : AppCompatActivity() {
    private lateinit var store: Store

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = Store(this)
        // Back from History is back to Pending; from anywhere else it is the
        // system's own Back.
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (historyShown()) return showPending()
                isEnabled = false
                onBackPressedDispatcher.onBackPressed()
                isEnabled = true
            }
        })
        route()
    }

    private fun route() = when {
        store.token.isEmpty() -> showSignIn("")
        store.mustChangePassword -> showChangePassword()
        else -> {
            PollService.start(this)
            showPending()
            askPermissions()
        }
    }

    private fun api(origin: String = store.server) = store.api(origin)

    /** Run [work] off the main thread and hand its outcome to [done] on it. */
    private fun <T> later(work: () -> T, done: (Result<T>) -> Unit) {
        thread {
            val outcome = runCatching(work)
            runOnUiThread { if (!isDestroyed) done(outcome) }
        }
    }

    private fun message(text: String) {
        findViewById<TextView>(R.id.message).text = text
    }

    // ---- Sign-in ------------------------------------------------------------

    private fun showSignIn(text: String, offerRePair: Boolean = false) {
        setContentView(R.layout.activity_main)
        findViewById<TextView>(R.id.app_version).text =
            packageManager.getPackageInfo(packageName, 0).versionName
        findViewById<EditText>(R.id.server).setText(store.server)
        findViewById<EditText>(R.id.name).setText(store.name)
        message(text)
        findViewById<Button>(R.id.re_pair).visibility = if (offerRePair) View.VISIBLE else View.GONE
        findViewById<Button>(R.id.sign_in).setOnClickListener { signIn() }
        findViewById<Button>(R.id.re_pair).setOnClickListener {
            // Re-pair forgets the bundle and asks again, the Engineer comparing
            // the fingerprint as at first contact. Nothing re-pairs on its own.
            store.forgetBundle()
            signIn()
        }
    }

    private fun signIn() {
        val origin = when (val r = ServerAddress.parse(findViewById<EditText>(R.id.server).text.toString())) {
            is ServerAddress.Result.Refused -> return message(r.message)
            is ServerAddress.Result.Ok -> r.origin
        }
        val name = findViewById<EditText>(R.id.name).text.toString().trim()
        val password = findViewById<EditText>(R.id.password).text.toString()
        if (name.isEmpty() || password.isEmpty()) {
            return message("Enter your name and Own Password.")
        }
        setBusy(true)
        if (store.bundle.isEmpty() || store.pinnedFor != origin) {
            pair(origin) { login(origin, name, password) }
        } else {
            login(origin, name, password)
        }
    }

    private fun setBusy(busy: Boolean) {
        findViewById<Button>(R.id.sign_in).isEnabled = !busy
        findViewById<Button>(R.id.re_pair).isEnabled = !busy
        if (busy) message("Connecting...")
    }

    private fun signInFailed(e: Throwable) {
        setBusy(false)
        val err = e as? ApiError ?: ApiError(0, ApiError.UNREACHABLE)
        message(err.words())
        findViewById<Button>(R.id.re_pair).visibility = if (err.untrusted) View.VISIBLE else View.GONE
    }

    /**
     * First contact (ADR-0010): fetch the certificate unverified, show its
     * fingerprint, and pin it only on the Engineer's yes. Cancel writes nothing.
     */
    private fun pair(origin: String, then: () -> Unit) {
        later({ MobileApi.fetchOfferedCert(origin) }) { outcome ->
            val pem = outcome.getOrElse { return@later signInFailed(it) }
            if (pem == null) {
                setBusy(false)
                return@later message("The server at $origin did not offer a certificate to pair with.")
            }
            val fp = TrustBundle.fingerprint(TrustBundle.blocks(pem)[0])!!
            AlertDialog.Builder(this)
                .setTitle(R.string.title_pair)
                .setMessage(pairText(origin, fp))
                .setCancelable(false)
                .setPositiveButton(R.string.action_trust) { _, _ ->
                    store.bundle = pem
                    store.pinnedFor = origin
                    store.lastFingerprint = fp
                    then()
                }
                .setNegativeButton(R.string.action_cancel) { _, _ ->
                    setBusy(false)
                    message("Nothing was pinned. This phone does not trust the server.")
                }
                .show()
        }
    }

    /** The desktop's wording (common.cert_prompt_text), and its eight pairs to a line. */
    private fun pairText(origin: String, fp: String): String {
        val lines = fp.split(":").chunked(8).joinToString("\n") { it.joinToString(" ") }
        return "This is the first connection to\n$origin\nand this phone has no certificate " +
            "to check it against.\n\nSHA-256 fingerprint of the certificate it offered:\n\n" +
            "$lines\n\nCheck that against the Server GUI's SSL Certificate dialog, or the one " +
            "your desktop Notifier shows, before trusting. Trusting pins this certificate: " +
            "this phone will refuse to talk to anything else afterwards.\n\n" +
            "Cancel writes nothing and changes nothing."
    }

    private fun login(origin: String, name: String, password: String) {
        later({
            val api = api(origin)
            val result = api.login(name, password, "${Build.MANUFACTURER} ${Build.MODEL}")
            store.refreshTrust(api)
            result
        }) { outcome ->
            val result = outcome.getOrElse { return@later signInFailed(it) }
            store.server = origin
            store.name = result.name.ifEmpty { name }
            store.token = result.token
            store.mustChangePassword = result.mustChangePassword
            route()
        }
    }

    // ---- The two permissions the poll asks for ---------------------------------

    private val askNotifications =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { askBattery() }

    /**
     * Once per install, each after one sentence of why. Refused, the poll
     * still runs: no notification is shown without the first, and Doze holds
     * it back without the second.
     */
    private fun askPermissions() {
        if (store.askedPermissions) return
        store.askedPermissions = true
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            explain(R.string.why_notifications, { askBattery() }) {
                askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        } else {
            askBattery()
        }
    }

    private fun askBattery() {
        if (getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName)) return
        explain(R.string.why_battery, {}) {
            startActivity(
                Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName"))
            )
        }
    }

    private fun explain(why: Int, skip: () -> Unit, ask: () -> Unit) {
        AlertDialog.Builder(this)
            .setMessage(why)
            .setCancelable(false)
            .setPositiveButton(R.string.action_continue) { _, _ -> ask() }
            .setNegativeButton(R.string.action_not_now) { _, _ -> skip() }
            .show()
    }

    // ---- A Temporary Own Password -------------------------------------------

    private fun showChangePassword() {
        setContentView(R.layout.change_password)
        findViewById<Button>(R.id.log_out).setOnClickListener { logout() }
        findViewById<Button>(R.id.change).setOnClickListener {
            val current = findViewById<EditText>(R.id.current_password).text.toString()
            val new = findViewById<EditText>(R.id.new_password).text.toString()
            val repeat = findViewById<EditText>(R.id.repeat_password).text.toString()
            when {
                current.isEmpty() || new.isEmpty() -> message("Enter both passwords.")
                new != repeat -> message("The two new passwords are not the same.")
                else -> changePassword(current, new)
            }
        }
    }

    private fun changePassword(current: String, new: String) {
        findViewById<Button>(R.id.change).isEnabled = false
        message("Connecting...")
        val token = store.token
        later({ api().changePassword(token, current, new) }) { outcome ->
            outcome.exceptionOrNull()?.let {
                findViewById<Button>(R.id.change).isEnabled = true
                val err = it as? ApiError ?: ApiError(0, ApiError.UNREACHABLE)
                return@later if (err.sessionGone) sessionEnded() else message(err.words())
            }
            // The change ends every Mobile Session the Engineer holds, this
            // one included (ADR-0024), so the phone signs in again with it.
            store.forgetSession()
            PollService.stop(this)
            showSignIn("Your Own Password is changed. Sign in with it.")
        }
    }

    // ---- Pending ------------------------------------------------------------

    private var rows: List<Transaction> = emptyList()
    private val sending = mutableSetOf<Int>()
    private var loading = false
    private var paused = false
    private var pullFrom = -1f

    private fun showPending() {
        setContentView(R.layout.pending)
        findViewById<TextView>(R.id.signed_in_as).text = "Signed in as ${store.name}"
        findViewById<TextView>(R.id.signed_in_server).text = store.server
        findViewById<Button>(R.id.log_out).setOnClickListener { logout() }
        findViewById<Button>(R.id.history).setOnClickListener { showHistory() }
        findViewById<Button>(R.id.interval).setOnClickListener { askInterval() }
        showInterval()
        rows = emptyList()
        drawRows()
        refreshPending()
    }

    private fun pendingShown() = findViewById<View>(R.id.pending_list) != null

    private fun showInterval() {
        findViewById<Button>(R.id.interval).text = getString(R.string.action_interval, store.pollSeconds)
    }

    /** The poll's interval, 30 to 300 s; a number outside that is held to it. */
    private fun askInterval() {
        val seconds = EditText(this)
        seconds.inputType = InputType.TYPE_CLASS_NUMBER
        seconds.setText(store.pollSeconds.toString())
        val frame = FrameLayout(this)
        frame.setPadding(dp(20), 0, dp(20), 0)
        frame.addView(seconds)
        AlertDialog.Builder(this)
            .setTitle(R.string.title_interval)
            .setMessage(R.string.explain_interval)
            .setView(frame)
            .setPositiveButton(R.string.action_save) { _, _ ->
                seconds.text.toString().toIntOrNull()?.let { store.pollSeconds = it }
                if (pendingShown()) showInterval()
            }
            .setNegativeButton(R.string.action_cancel, null)
            .show()
    }

    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()

    /** Ask the server again. The rows on screen stay until it answers. */
    private fun refreshPending() {
        if (loading) return
        loading = true
        message("Refreshing...")
        val token = store.token
        later({
            val api = api()
            val got = api.pending(token)
            store.refreshTrust(api)
            got
        }) { outcome ->
            loading = false
            if (!pendingShown()) return@later
            outcome.exceptionOrNull()?.let { return@later failed(it) }
            rows = outcome.getOrThrow()
            // On screen is told: the poll does not notify about these again.
            store.seen = store.seen + rows.map { it.id }
            drawRows()
            message(if (rows.isEmpty()) "Nothing is Pending. Pull down to refresh." else "")
        }
    }

    /** A refusal that is about the session rather than one row. */
    private fun failed(e: Throwable) {
        val err = e as? ApiError ?: ApiError(0, ApiError.UNREACHABLE)
        when {
            err.sessionGone -> sessionEnded()
            err.code == "password_change_required" -> {
                store.mustChangePassword = true
                route()
            }
            else -> message(err.words())
        }
    }

    private fun drawRows() {
        val list = findViewById<LinearLayout>(R.id.pending_list)
        list.removeAllViews()
        for (t in rows) list.addView(rowView(t))
    }

    private fun rowView(t: Transaction): View {
        val box = LinearLayout(this)
        box.orientation = LinearLayout.VERTICAL
        box.setPadding(0, dp(12), 0, dp(12))
        box.addView(TextView(this).apply {
            text = t.identifiers()
            textSize = 18f
        })
        box.addView(TextView(this).apply { text = t.details() })
        val buttons = LinearLayout(this)
        for ((label, ask) in listOf(R.string.action_confirm to ::askConfirm, R.string.action_reject to ::askReject)) {
            buttons.addView(Button(this).apply {
                setText(label)
                isEnabled = t.id !in sending
                setOnClickListener { ask(t) }
            }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        }
        box.addView(buttons)
        return box
    }

    private fun askConfirm(t: Transaction) {
        AlertDialog.Builder(this)
            .setTitle(R.string.title_confirm)
            .setMessage(t.identifiers() + "\n\n" + t.details())
            .setPositiveButton(R.string.action_confirm) { _, _ ->
                answer(t, "Confirmed.") { api, token -> api.confirm(token, t.id) }
            }
            .setNegativeButton(R.string.action_cancel, null)
            .show()
    }

    /** Reject stays disabled until a reason is typed (CONTEXT.md **Rejected**). */
    private fun askReject(t: Transaction) {
        val reason = EditText(this)
        reason.setHint(R.string.hint_reason)
        // The server cuts a reason at 500; cut here so what is sent is what was seen.
        reason.filters = arrayOf(InputFilter.LengthFilter(500))
        val frame = FrameLayout(this)
        frame.setPadding(dp(20), 0, dp(20), 0)
        frame.addView(reason)
        val dialog = AlertDialog.Builder(this)
            .setTitle(R.string.title_reject)
            .setMessage(t.identifiers())
            .setView(frame)
            .setPositiveButton(R.string.action_reject) { _, _ ->
                val why = reason.text.toString().trim()
                answer(t, "Rejected.") { api, token -> api.reject(token, t.id, why) }
            }
            .setNegativeButton(R.string.action_cancel, null)
            .show()
        val button = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
        button.isEnabled = false
        reason.doAfterTextChanged { button.isEnabled = Answer.reasonGiven(it?.toString() ?: "") }
    }

    private fun answer(t: Transaction, done: String, call: (MobileApi, String) -> Unit) {
        sending.add(t.id)
        drawRows()
        message("Sending...")
        val token = store.token
        later({ call(api(), token) }) { outcome ->
            sending.remove(t.id)
            if (!pendingShown()) return@later
            val err = outcome.exceptionOrNull()?.let { it as? ApiError ?: ApiError(0, ApiError.UNREACHABLE) }
            if (err != null && (err.sessionGone || err.code == "password_change_required")) {
                return@later failed(err)
            }
            val after = Answer.after(rows, t.id, done, err)
            rows = after.rows
            drawRows()
            message(after.message)
        }
    }

    // ---- History ------------------------------------------------------------

    private var history: List<Transaction> = emptyList()
    private var historyFilter = ""
    private var historyPage = 0
    // Which request the screen is waiting for: a filter changed while a page
    // was on its way makes that page stale, and it is dropped when it lands.
    private var historyAsked = 0

    /** Read-only: no row here has a Confirm or a Reject. */
    private fun showHistory() {
        setContentView(R.layout.history)
        findViewById<Button>(R.id.back_to_pending).setOnClickListener { showPending() }
        findViewById<Button>(R.id.load_more).setOnClickListener { loadHistory(historyPage + 1) }
        history = emptyList()
        historyPage = 0
        val filter = findViewById<Spinner>(R.id.history_filter)
        filter.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item,
            History.FILTERS.map { it.second })
        filter.setSelection(History.FILTERS.indexOfFirst { it.first == historyFilter })
        // Fires once as the Spinner is laid out, which is what loads page 1.
        filter.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                historyFilter = History.FILTERS[position].first
                loadHistory(1)
            }

            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }
    }

    private fun historyShown() = findViewById<View>(R.id.history_list) != null

    private fun loadHistory(page: Int) {
        val ask = ++historyAsked
        findViewById<Button>(R.id.load_more).isEnabled = false
        message("Loading...")
        val token = store.token
        val state = historyFilter
        later({ api().history(token, state, page) }) { outcome ->
            if (ask != historyAsked || !historyShown()) return@later
            findViewById<Button>(R.id.load_more).isEnabled = true
            outcome.exceptionOrNull()?.let { return@later failed(it) }
            val got = outcome.getOrThrow()
            val list = findViewById<LinearLayout>(R.id.history_list)
            if (page == 1) {
                list.removeAllViews()
                // A new filter starts at its newest row, not where the last one was left.
                findViewById<ScrollView>(R.id.history_scroll).scrollTo(0, 0)
                history = got.rows
            } else {
                history = History.append(history, got.rows)
            }
            historyPage = page
            // Only the rows not drawn yet, so Load more keeps the place read to.
            for (t in history.drop(list.childCount)) list.addView(historyRow(t))
            findViewById<Button>(R.id.load_more).visibility =
                if (got.hasMore) View.VISIBLE else View.GONE
            message(History.count(history.size, got.total))
        }
    }

    private fun historyRow(t: Transaction): View {
        val box = LinearLayout(this)
        box.orientation = LinearLayout.VERTICAL
        box.setPadding(0, dp(12), 0, dp(12))
        box.addView(TextView(this).apply {
            text = t.identifiers()
            textSize = 18f
        })
        box.addView(TextView(this).apply { text = t.historyDetails() })
        return box
    }

    override fun onPause() {
        super.onPause()
        paused = true
    }

    /** Back in the app: the desktop or the Storekeeper may have moved things since. */
    override fun onResume() {
        super.onResume()
        if (paused && pendingShown()) refreshPending()
        paused = false
    }

    /**
     * Pull-to-refresh by hand: a downward drag that starts with the list at
     * its top. SwipeRefreshLayout would do it at the cost of a dependency, and
     * the project holds to AndroidX core and appcompat.
     */
    override fun dispatchTouchEvent(e: MotionEvent): Boolean {
        val scroll = findViewById<ScrollView>(R.id.pending_scroll)
        if (scroll != null) {
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> pullFrom = if (scroll.scrollY == 0) e.rawY else -1f
                MotionEvent.ACTION_UP -> {
                    if (pullFrom >= 0 && e.rawY - pullFrom > dp(96)) refreshPending()
                    pullFrom = -1f
                }
                MotionEvent.ACTION_CANCEL -> pullFrom = -1f
            }
        }
        return super.dispatchTouchEvent(e)
    }

    /**
     * Ends the Mobile Session on the server and forgets the token. The token
     * is forgotten whatever the server answered: a phone that cannot reach
     * the server still signs out, and the session lapses there in a day.
     */
    private fun logout() {
        val token = store.token
        PollService.stop(this)
        later({ api().logout(token) }) {
            store.forgetSession()
            showSignIn("Logged out.")
        }
    }

    private fun sessionEnded() {
        store.forgetSession()
        PollService.stop(this)
        showSignIn(ApiError(401, "no_session").words())
    }
}
