package com.subhadeep.novatica

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Favorite
import androidx.compose.material.icons.filled.FavoriteBorder
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.media3.common.MediaItem
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale

private const val MASTER_URL = "https://raw.githubusercontent.com/subhadeephazra/India-Global-IPTV/main/master.m3u"
private const val BASE_URL = "https://iptv-org.github.io/iptv"
private val LANGUAGE_URLS = mapOf(
    "Odia" to "$BASE_URL/languages/ori.m3u",
    "Bengali" to "$BASE_URL/languages/ben.m3u",
    "Hindi" to "$BASE_URL/languages/hin.m3u"
)
private val GENRES = listOf("All", "Entertainment", "Devotional", "Music", "News")
private val APP_BG = Color(0xFF090D16)
private val PANEL = Color(0xFF151C2B)
private val ACCENT = Color(0xFFFF465A)
private val MUTED = Color(0xFF9AA6BA)

data class TvChannel(val name: String, val url: String, val category: String, val language: String, val tvgId: String)
data class M3uEntry(val info: String, val url: String) {
    fun attr(key: String): String = Regex("(?i)" + Regex.escape(key) + "=\"([^\"]*)\"")
        .find(info)?.groupValues?.getOrNull(1).orEmpty()
    val name: String get() = info.substringAfterLast(",").trim().ifBlank { "Unknown channel" }
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = android.graphics.Color.rgb(9, 13, 22)
        window.navigationBarColor = android.graphics.Color.rgb(9, 13, 22)
        setContent { NovaticaApp() }
    }
}

private suspend fun fetchText(url: String): String = withContext(Dispatchers.IO) {
    val connection = (URL(url).openConnection() as HttpURLConnection).apply {
        connectTimeout = 20000
        readTimeout = 45000
        setRequestProperty("User-Agent", "NovaticaMobile/1.0")
    }
    try { connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() } }
    finally { connection.disconnect() }
}

private fun parseM3u(text: String): List<M3uEntry> {
    val result = mutableListOf<M3uEntry>()
    var pending: String? = null
    text.lineSequence().map { it.trim() }.filter { it.isNotEmpty() }.forEach { line ->
        if (line.startsWith("#EXTINF", ignoreCase = true)) pending = line
        else if (pending != null && line.startsWith("http", ignoreCase = true)) {
            result += M3uEntry(pending!!, line)
            pending = null
        }
    }
    return result
}

private suspend fun loadChannels(): List<TvChannel> = withContext(Dispatchers.IO) {
    val master = parseM3u(fetchText(MASTER_URL))
    val languageIndexes = LANGUAGE_URLS.mapValues { (_, url) ->
        val entries = parseM3u(fetchText(url))
        Pair(
            entries.map { it.attr("tvg-id").lowercase(Locale.ROOT) }.filter { it.isNotBlank() }.toSet(),
            entries.map { it.url }.toSet()
        )
    }
    val result = mutableListOf<TvChannel>()
    val seen = mutableSetOf<String>()
    for (entry in master) {
        if (!seen.add(entry.url)) continue
        val id = entry.attr("tvg-id").lowercase(Locale.ROOT)
        val language = languageIndexes.entries.firstOrNull { (_, index) ->
            entry.url in index.second || (id.isNotBlank() && id in index.first)
        }?.key ?: continue
        val category = entry.attr("group-title").trim().replaceFirstChar {
            if (it.isLowerCase()) it.titlecase(Locale.ROOT) else it.toString()
        }
        if (category !in GENRES.drop(1)) continue
        result += TvChannel(entry.name, entry.url, category, language, id)
    }
    result.sortedWith(compareBy<TvChannel>(
        { LANGUAGE_URLS.keys.indexOf(it.language) },
        { GENRES.indexOf(it.category) },
        { it.name.lowercase(Locale.ROOT) }
    ))
}

@Composable
private fun NovaticaApp() {
    var channels by remember { mutableStateOf<List<TvChannel>>(emptyList()) }
    var selectedLanguage by remember { mutableStateOf("Odia") }
    var selectedGenre by remember { mutableStateOf("All") }
    var search by remember { mutableStateOf("") }
    var favourites by remember { mutableStateOf(setOf<String>()) }
    var showFavourites by remember { mutableStateOf(false) }
    var playing by remember { mutableStateOf<TvChannel?>(null) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadKey by remember { mutableIntStateOf(0) }

    LaunchedEffect(reloadKey) {
        loading = true
        error = null
        try {
            channels = loadChannels()
            if (channels.isEmpty()) error = "No matching channels were found. Please try again later."
        } catch (_: Exception) {
            error = "Couldn't load the playlist. Check your internet connection and try again."
        } finally { loading = false }
    }

    BackHandler(enabled = playing != null) { playing = null }
    val visibleChannels = channels.filter { c ->
        c.language == selectedLanguage &&
            (selectedGenre == "All" || c.category == selectedGenre) &&
            (!showFavourites || c.url in favourites) &&
            (search.isBlank() || c.name.contains(search, ignoreCase = true))
    }

    MaterialTheme(colorScheme = darkColorScheme(primary = ACCENT, background = APP_BG, surface = PANEL, onBackground = Color.White, onSurface = Color.White)) {
        Box(Modifier.fillMaxSize().background(APP_BG)) {
            Column(Modifier.fillMaxSize()) {
                Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("NOVATICA", color = Color.White, fontSize = 23.sp, fontWeight = FontWeight.Black, letterSpacing = 2.sp)
                        Text("REGIONAL TV • LIVE", color = MUTED, fontSize = 10.sp, letterSpacing = 2.sp)
                    }
                    TextButton(onClick = { showFavourites = !showFavourites }) {
                        Icon(Icons.Default.Favorite, contentDescription = null, tint = if (showFavourites) ACCENT else MUTED)
                        Spacer(Modifier.width(5.dp))
                        Text(if (showFavourites) "All channels" else "Favourites", color = Color.White)
                    }
                    IconButton(onClick = { reloadKey++ }) { Icon(Icons.Default.Refresh, contentDescription = "Refresh playlist", tint = Color.White) }
                }

                Text("Choose your language", Modifier.padding(start = 20.dp, top = 4.dp, bottom = 10.dp), color = MUTED, fontSize = 12.sp)
                Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("Odia", "Bengali", "Hindi").forEach { lang ->
                        val selected = selectedLanguage == lang
                        Surface(
                            modifier = Modifier.weight(1f).clickable { selectedLanguage = lang; selectedGenre = "All"; showFavourites = false },
                            color = if (selected) ACCENT else PANEL,
                            shape = RoundedCornerShape(14.dp)
                        ) {
                            Column(Modifier.padding(vertical = 12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                                Text(when (lang) { "Odia" -> "ଓଡ଼ିଆ"; "Bengali" -> "বাংলা"; else -> "हिन्दी" }, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = Color.White)
                                Text(lang, fontSize = 11.sp, color = Color.White.copy(alpha = 0.78f))
                            }
                        }
                    }
                }

                OutlinedTextField(
                    value = search, onValueChange = { search = it },
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 14.dp),
                    placeholder = { Text("Search channels", color = MUTED) }, singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    colors = OutlinedTextFieldDefaults.colors(
                        focusedBorderColor = ACCENT, unfocusedBorderColor = PANEL,
                        focusedTextColor = Color.White, unfocusedTextColor = Color.White, cursorColor = ACCENT
                    )
                )

                Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                    GENRES.forEach { genre ->
                        val selected = selectedGenre == genre
                        Surface(
                            modifier = Modifier.weight(1f).clickable { selectedGenre = genre },
                            color = if (selected) Color(0xFF3A2030) else PANEL,
                            shape = RoundedCornerShape(50)
                        ) {
                            Text(genre, modifier = Modifier.padding(horizontal = 5.dp, vertical = 10.dp),
                                color = if (selected) Color(0xFFFF8290) else MUTED, fontSize = 10.sp,
                                fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium, maxLines = 1)
                        }
                    }
                }

                Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(if (showFavourites) "YOUR FAVOURITES" else "$selectedLanguage CHANNELS",
                        color = Color.White, fontSize = 12.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp, modifier = Modifier.weight(1f))
                    Text("${visibleChannels.size} channels", color = MUTED, fontSize = 11.sp)
                }

                when {
                    loading -> Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            CircularProgressIndicator(color = ACCENT)
                            Spacer(Modifier.height(12.dp))
                            Text("Loading your channels…", color = MUTED)
                        }
                    }
                    error != null -> Box(Modifier.weight(1f).fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            Text(error!!, color = Color.White)
                            Spacer(Modifier.height(12.dp))
                            Button(onClick = { reloadKey++ }, colors = ButtonDefaults.buttonColors(containerColor = ACCENT)) { Text("Try again") }
                        }
                    }
                    visibleChannels.isEmpty() -> Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                        Text("No channels in this selection.", color = MUTED)
                    }
                    else -> LazyColumn(
                        modifier = Modifier.weight(1f),
                        contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 14.dp),
                        verticalArrangement = Arrangement.spacedBy(9.dp)
                    ) {
                        items(visibleChannels, key = { it.url }) { channel ->
                            ChannelRow(channel, channel.url in favourites,
                                onFavourite = { favourites = if (channel.url in favourites) favourites - channel.url else favourites + channel.url },
                                onPlay = { playing = channel })
                        }
                    }
                }
                Text("Built with ❤️ by Subhadeep Hazra",
                    modifier = Modifier.fillMaxWidth().background(Color(0xFF0E1420)).padding(vertical = 13.dp),
                    color = MUTED, fontSize = 11.sp, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
            }
            if (playing != null) PlayerDialog(playing!!, onClose = { playing = null })
        }
    }
}

@Composable
private fun ChannelRow(channel: TvChannel, favourite: Boolean, onFavourite: () -> Unit, onPlay: () -> Unit) {
    Surface(color = PANEL, shape = RoundedCornerShape(15.dp), modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.clickable(onClick = onPlay).padding(horizontal = 13.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(42.dp).background(Color(0xFF263247), RoundedCornerShape(12.dp)), contentAlignment = Alignment.Center) {
                Icon(Icons.Default.PlayArrow, contentDescription = "Play", tint = ACCENT, modifier = Modifier.size(25.dp))
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(channel.name, color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(channel.category, color = MUTED, fontSize = 11.sp)
            }
            IconButton(onClick = onFavourite) {
                Icon(if (favourite) Icons.Default.Favorite else Icons.Default.FavoriteBorder,
                    contentDescription = "Favourite", tint = if (favourite) ACCENT else MUTED)
            }
        }
    }
}

@Composable
private fun PlayerDialog(channel: TvChannel, onClose: () -> Unit) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val player = remember(channel.url) {
        ExoPlayer.Builder(context).build().apply {
            setMediaItem(MediaItem.fromUri(channel.url))
            prepare()
            playWhenReady = true
        }
    }
    DisposableEffect(player) { onDispose { player.release() } }
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Column(Modifier.fillMaxSize().background(Color.Black)) {
            Row(Modifier.fillMaxWidth().background(Color(0xFF111827)).padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(channel.name, color = Color.White, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                TextButton(onClick = onClose) { Text("Close", color = Color.White) }
            }
            AndroidView(factory = { ctx -> PlayerView(ctx).apply { player = player; useController = true } },
                modifier = Modifier.fillMaxWidth().weight(1f))
            Text("NOVATICA MOBILE", Modifier.fillMaxWidth().padding(12.dp), color = MUTED, fontSize = 10.sp,
                textAlign = androidx.compose.ui.text.style.TextAlign.Center, letterSpacing = 2.sp)
        }
    }
}
