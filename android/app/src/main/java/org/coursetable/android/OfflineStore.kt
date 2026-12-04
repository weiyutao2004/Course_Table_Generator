package org.coursetable.android

import android.content.Context
import android.util.AtomicFile
import org.json.JSONObject
import java.io.File
import java.io.FileNotFoundException

internal class OfflineStore(context: Context) {
    private val state = AtomicFile(File(context.filesDir, "schedule.json"))
    private val previous = AtomicFile(File(context.filesDir, "backup-before-restore.json"))

    fun read(): JSONObject = try {
        validateBackup(JSONObject(state.readFully().toString(Charsets.UTF_8)))
    } catch (_: FileNotFoundException) {
        emptyBackup()
    }

    fun save(document: JSONObject) = write(state, validateBackup(document))

    fun restore(incoming: JSONObject, current: JSONObject) {
        validateBackup(incoming)
        write(previous, current)
        save(incoming)
    }

    fun previousBackup(): JSONObject = validateBackup(JSONObject(previous.readFully().toString(Charsets.UTF_8)))

    private fun write(file: AtomicFile, document: JSONObject) {
        val stream = file.startWrite()
        try {
            stream.write(document.toString(2).toByteArray(Charsets.UTF_8))
            file.finishWrite(stream)
        } catch (error: Exception) {
            file.failWrite(stream)
            throw error
        }
    }
}
