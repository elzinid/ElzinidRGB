// Lê a temperatura de um processador AMD Ryzen pelo PawnIO e entrega a quem perguntar.
// Roda como administrador, então faz o mínimo: não recebe nenhum dado de ninguém, só responde um número.
// Fica dormindo entre uma pergunta e outra e se fecha sozinho quando param de perguntar.
using System;
using System.IO;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Threading;

static class TemperaturaCPU
{
    const string Cano = "ElzinidRGB.TemperaturaCPU";
    const int SemPerguntas = 15000;                 // ms até se fechar
    const ulong Endereco = 0x00059800;              // THM_TCON_CUR_TMP, nos Ryzen (famílias 17h a 1Ah)

    [DllImport(@"C:\Program Files\PawnIO\PawnIOLib.dll")] static extern int pawnio_open(out IntPtr h);
    [DllImport(@"C:\Program Files\PawnIO\PawnIOLib.dll")] static extern int pawnio_load(IntPtr h, byte[] blob, UIntPtr n);
    [DllImport(@"C:\Program Files\PawnIO\PawnIOLib.dll", CharSet = CharSet.Ansi)]
    static extern int pawnio_execute(IntPtr h, string nome, ulong[] entra, UIntPtr ne, ulong[] sai, UIntPtr ns, out UIntPtr n);
    [DllImport(@"C:\Program Files\PawnIO\PawnIOLib.dll")] static extern int pawnio_close(IntPtr h);

    static string Ler(IntPtr h, Mutex pci)
    {
        // o mesmo aviso de "ocupado" que os outros programas de sensores usam
        bool meu = false;
        try { meu = pci.WaitOne(200); } catch (AbandonedMutexException) { meu = true; }
        if (!meu) return "ocupado";
        ulong[] sai = new ulong[1];
        UIntPtr n;
        int r;
        try { r = pawnio_execute(h, "ioctl_read_smn", new ulong[] { Endereco }, (UIntPtr)1, sai, (UIntPtr)1, out n); }
        finally { pci.ReleaseMutex(); }
        if (r < 0) return "erro " + r.ToString("X8");
        uint v = (uint)sai[0];
        double t = (v >> 21) * 0.125;
        if ((v & 0x80000) != 0 || (v & 0x30000) == 0x30000) t -= 49;       // escala que começa em -49
        return t.ToString("0.0", System.Globalization.CultureInfo.InvariantCulture);
    }

    static int Main()
    {
        IntPtr h = IntPtr.Zero;
        string falha = null;
        int r = pawnio_open(out h);
        if (r >= 0)
        {
            byte[] blob = File.ReadAllBytes(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "AMDFamily17.bin"));
            r = pawnio_load(h, blob, (UIntPtr)(uint)blob.Length);
        }
        if (r < 0) falha = "erro " + r.ToString("X8");

        MutexSecurity todos = new MutexSecurity();
        todos.AddAccessRule(new MutexAccessRule(new SecurityIdentifier(WellKnownSidType.WorldSid, null), MutexRights.FullControl, AccessControlType.Allow));
        bool novo;
        Mutex pci = new Mutex(false, @"Global\Access_PCI", out novo, todos);

        PipeSecurity quem = new PipeSecurity();     // quem está no PC só pode ler
        quem.AddAccessRule(new PipeAccessRule(WindowsIdentity.GetCurrent().User, PipeAccessRights.FullControl, AccessControlType.Allow));
        quem.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.InteractiveSid, null), PipeAccessRights.Read, AccessControlType.Allow));
        try
        {
            using (NamedPipeServerStream cano = new NamedPipeServerStream(Cano, PipeDirection.Out, 1, PipeTransmissionMode.Byte,
                                                                          PipeOptions.Asynchronous, 0, 64, quem))
            {
                while (true)
                {
                    IAsyncResult espera = cano.BeginWaitForConnection(null, null);
                    if (!espera.AsyncWaitHandle.WaitOne(SemPerguntas)) return 0;
                    try
                    {
                        cano.EndWaitForConnection(espera);
                        byte[] b = Encoding.ASCII.GetBytes(falha ?? Ler(h, pci));
                        cano.Write(b, 0, b.Length);
                        cano.WaitForPipeDrain();
                    }
                    catch (IOException) { }         // quem perguntou foi embora
                    cano.Disconnect();
                }
            }
        }
        catch (IOException) { return 1; }           // já existe um rodando
        finally { if (h != IntPtr.Zero) pawnio_close(h); }
    }
}
