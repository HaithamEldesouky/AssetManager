package com.sd.assetnotifier

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import kotlin.concurrent.thread

/**
 * The background poll (116): a foreground service, with its persistent
 * notification, that asks `GET /mobile/v1/pending` every [Store.pollSeconds]
 * and raises a local notification for each Pending Transaction this install
 * has not seen. No Firebase and no push service (ADR-0023): the phone asks.
 *
 * The same cycle fetches `cert/next`, so a rotation reaches a phone that is
 * never opened (ADR-0020).
 *
 * A partial wake lock is held while the service runs, because a sleeping
 * thread does not wake from a suspended CPU on its own. Doze honours that wake
 * lock and lets the requests out only for an app exempt from battery
 * optimisation, which is why MainActivity asks for the exemption; refused, the
 * poll still runs whenever the phone is awake, and less reliably otherwise.
 *
 * A 401 that ends the Mobile Session forgets the token and stops the service.
 * Anything else that goes wrong - the server unreachable above all - is
 * silent: no notification, no error, the next cycle asks again.
 */
class PollService : Service() {
    private lateinit var store: Store
    private lateinit var wakeLock: PowerManager.WakeLock
    @Volatile private var running = false
    private var worker: Thread? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        store = Store(this)
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_RUNNING, getString(R.string.channel_running), NotificationManager.IMPORTANCE_MIN)
        )
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_PENDING, getString(R.string.channel_pending), NotificationManager.IMPORTANCE_HIGH)
        )
        wakeLock = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "AssetNotifier:poll")
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val notice = Notification.Builder(this, CHANNEL_RUNNING)
            .setSmallIcon(android.R.drawable.stat_notify_sync_noanim)
            .setContentText(getString(R.string.notice_running))
            .setContentIntent(openPending())
            .setOngoing(true)
            .build()
        // Called before anything else, a restart with no session included:
        // a foreground service that does not call this in time is an ANR.
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(ID_RUNNING, notice, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(ID_RUNNING, notice)
        }
        if (store.token.isEmpty()) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (worker == null) {
            running = true
            if (!wakeLock.isHeld) wakeLock.acquire()
            worker = thread { loop() }
        }
        return START_STICKY
    }

    override fun onDestroy() {
        running = false
        worker?.interrupt()
        if (wakeLock.isHeld) wakeLock.release()
        super.onDestroy()
    }

    private fun loop() {
        try {
            while (running) {
                cycle()
                Thread.sleep(store.pollSeconds * 1000L)
            }
        } catch (e: InterruptedException) {
            return
        }
    }

    private fun cycle() {
        val token = store.token
        if (token.isEmpty()) return end()
        try {
            val api = store.api()
            val pending = api.pending(token)
            store.refreshTrust(api)
            val checked = Poll.check(store.seen, pending)
            store.seen = checked.keep
            for (t in checked.fresh) raise(t)
        } catch (e: ApiError) {
            if (e.sessionGone) {
                store.forgetSession()
                end()
            }
        } catch (e: Exception) {
            // A bundle that will not load, an answer that will not parse:
            // the app says so when it is opened. The poll stays silent.
        }
    }

    private fun end() {
        running = false
        stopSelf()
    }

    private fun raise(t: Transaction) {
        val n = Notification.Builder(this, CHANNEL_PENDING)
            .setSmallIcon(android.R.drawable.stat_notify_more)
            .setContentTitle(getString(R.string.notice_pending))
            .setContentText(t.identifiers().replace("\n", "  "))
            .setStyle(Notification.BigTextStyle().bigText(t.identifiers() + "\n" + t.details()))
            .setContentIntent(openPending())
            .setAutoCancel(true)
            .build()
        // Without the notification permission this is dropped by the system.
        getSystemService(NotificationManager::class.java).notify(t.id, n)
    }

    /** MainActivity opens on the Pending screen whenever a session is held. */
    private fun openPending(): PendingIntent = PendingIntent.getActivity(
        this, 0,
        Intent(this, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    companion object {
        private const val CHANNEL_RUNNING = "running"
        private const val CHANNEL_PENDING = "pending"
        // A new Pending Transaction's notification takes its id; this one sits far above them.
        private const val ID_RUNNING = 0x7fffffff

        fun start(context: Context) {
            context.startForegroundService(Intent(context, PollService::class.java))
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, PollService::class.java))
        }
    }
}

/** Polling resumes after a reboot if a Mobile Session is held. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return
        if (Store(context).token.isNotEmpty()) PollService.start(context)
    }
}
