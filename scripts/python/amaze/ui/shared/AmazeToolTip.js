// When the last Amaze tip closed, one clock for every tip in the engine: a tip soon after shows sooner.
.pragma library

var closedAt = 0

function mark() {
    closedAt = Date.now()
}

function following(within) {
    return Date.now() - closedAt < within
}
