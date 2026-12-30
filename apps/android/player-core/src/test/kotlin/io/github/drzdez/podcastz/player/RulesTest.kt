package io.github.drzdez.podcastz.player

import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

/** The shared test data in rules.json. */
class RulesTest {
    private val data = Json.parseToJsonElement(javaClass.getResource("/rules.json")!!.readText()).jsonObject
    private fun rows(name: String) = data[name]!!.jsonArray.map { it.jsonArray }
    private fun JsonElement.text() = jsonPrimitive.contentOrNull
    private val episodes = rows("episodes").map { (id, podcast, optional) ->
        Episode(id.text()!!, "Title", "", podcastId = podcast.text()!!, optional = optional.jsonPrimitive.boolean)
    }

    @Test fun autoplay() = rows("autoplay").forEach { (id, optional, next) ->
        assertEquals("$id", next.text(), Series.autoplay(episodes, id.text()!!, optional.jsonPrimitive.boolean)?.id)
    }

    @Test fun afterEnd() = rows("after_end").forEach { (value, mode) -> assertEquals(mode.text(), AfterEnd.parse(value.text()).name) }

    @Test fun skip() = data["skip"]!!.jsonArray.map { it.jsonObject }.forEach { case ->
        val skip = EpisodeSkip()
        var at = case["at"]!!.jsonArray.let { Place(it[0].text()!!, it[1].jsonPrimitive.long) }
        for ((action, id, position) in case["steps"]!!.jsonArray.map { it.jsonArray }) {
            val expected = id.text()?.let { Place(it, position.jsonPrimitive.long) }
            val got = when (action.text()) {
                "next" -> skip.next(episodes, at)
                "previous" -> skip.previous(episodes, at)
                else -> expected
            }
            assertEquals(case["name"]!!.text(), expected, got)
            at = got ?: at
        }
    }
}
