main()
{
}

init()
{
    level thread t6_watchdog_heartbeat();
}

t6_watchdog_heartbeat()
{
    sequence = 0;

    for (;;)
    {
        sequence++;
        LogPrint("T6_WATCHDOG_HEARTBEAT " + sequence + "\n");
        wait 2;
    }
}
