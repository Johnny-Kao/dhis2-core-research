import java.util.*;
import java.util.stream.Stream;

/** Isolated selection-kernel screening. Not a DHIS2 endpoint benchmark. */
public class EventSelectionScreen {
  record Event(int stage, Integer date, int value) {}
  record Enrollment(int program, Integer date, List<Event> events) {}
  record EnrollmentKey(int program, int offset) {}
  record EventKey(EnrollmentKey enrollment, int stage, int offset) {}
  static final Comparator<Enrollment> ENROLLMENT_ORDER =
      Comparator.comparing(Enrollment::date, Comparator.nullsFirst(Comparator.naturalOrder())).reversed();
  static final Comparator<Event> EVENT_ORDER =
      Comparator.comparing(Event::date, Comparator.nullsFirst(Comparator.naturalOrder())).reversed();

  static <T> Optional<T> select(Stream<T> values, Comparator<T> order, int offset) {
    return offset > 0 ? values.sorted(order.reversed()).skip(offset-1L).findFirst()
        : values.sorted(order).skip(-offset).findFirst();
  }
  static Optional<Enrollment> enrollment(List<Enrollment> doc, EnrollmentKey key) {
    return select(doc.stream().filter(e -> e.program()==key.program()), ENROLLMENT_ORDER, key.offset());
  }
  static Optional<Event> event(Optional<Enrollment> enr, EventKey key) {
    return enr.flatMap(e -> select(e.events().stream().filter(v -> v.stage()==key.stage()), EVENT_ORDER, key.offset()));
  }
  static List<List<Enrollment>> fixture(int rows, int events) {
    var result = new ArrayList<List<Enrollment>>();
    var rng = new Random(42);
    for(int r=0;r<rows;r++){
      var es = new ArrayList<Enrollment>();
      for(int e=0;e<8;e++){
        var vs=new ArrayList<Event>();
        for(int i=0;i<events;i++)vs.add(new Event(i%3,i%9==0?null:rng.nextInt(events/2+1),rng.nextInt()));
        es.add(new Enrollment(e%2,e%4==0?null:e%3,vs));
      }
      result.add(es);
    }
    return result;
  }
  static List<EventKey> keys(int cols){
    var ks=new ArrayList<EventKey>();
    for(int c=0;c<cols;c++)ks.add(new EventKey(new EnrollmentKey(c%2,c%3-1),c%3,c%4-1));
    return ks;
  }
  static long run(List<List<Enrollment>> docs,List<EventKey> keys,boolean candidate) {
    long checksum=0;
    for(var doc:docs){
      var enrollments=new HashMap<EnrollmentKey,Optional<Enrollment>>();
      var events=new HashMap<EventKey,Optional<Event>>();
      for(var key:keys){
        for(int access=0;access<2;access++){
          Optional<Event> v;
          if(candidate){
            v=events.computeIfAbsent(key,k->event(enrollments.computeIfAbsent(k.enrollment(),x->enrollment(doc,x)),k));
          }else v=event(enrollment(doc,key.enrollment()),key);
          checksum=checksum*31+v.map(Event::value).orElse(0);
        }
      }
    }
    return checksum;
  }
  static double median(long[] x){Arrays.sort(x);return x[x.length/2]/1e6;}
  static void screen(int rows,int cols,int events) {
    var docs=fixture(rows,events);var keys=keys(cols);
    for(int i=0;i<3;i++)if(run(docs,keys,false)!=run(docs,keys,true))throw new AssertionError();
    long[] b=new long[5],c=new long[5];
    for(int i=0;i<5;i++){
      long t=System.nanoTime(),x,y;
      if(i%2==0){x=run(docs,keys,false);b[i]=System.nanoTime()-t;t=System.nanoTime();y=run(docs,keys,true);c[i]=System.nanoTime()-t;}
      else{y=run(docs,keys,true);c[i]=System.nanoTime()-t;t=System.nanoTime();x=run(docs,keys,false);b[i]=System.nanoTime()-t;}
      if(x!=y)throw new AssertionError("checksum mismatch");
    }
    System.out.printf(Locale.ROOT,"rows=%d columns=%d events/enrollment=%d baseline=%.3f ms candidate=%.3f ms outputs match%n",rows,cols,events,median(b),median(c));
  }
  public static void main(String[] args){screen(100,10,10);screen(1000,30,10);screen(1000,60,50);}
}
