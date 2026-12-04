// sdks/android/ArchAgentClient.kt
package com.archai.agent

import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

class ArchAgentClient(
    private val apiUrl: String,
    private val conversationId: String = "android-" + System.currentTimeMillis()
) {
    fun sendMessage(message: String, onResult: (String, Boolean) -> Unit) {
        Thread {
            try {
                val url = URL("$apiUrl/api/chat")
                val conn = url.openConnection() as HttpURLConnection
                conn.requestMethod = "POST"
                conn.setRequestProperty("Content-Type", "application/json")
                conn.doOutput = true

                val payload = JSONObject().apply {
                    put("conversation_id", conversationId)
                    put("message", message)
                    put("customer_info", JSONObject().put("channel", "mobile_android"))
                }

                OutputStreamWriter(conn.outputStream).use { it.write(payload.toString()) }

                if (conn.responseCode == 200) {
                    val resp = conn.inputStream.bufferedReader().use { it.readText() }
                    val json = JSONObject(resp)
                    onResult(json.optString("reply", "No reply"), true)
                } else {
                    onResult("Error: ${conn.responseCode}", false)
                }
            } catch (e: Exception) {
                onResult("Connection failed: ${e.message}", false)
            }
        }.start()
    }
}
